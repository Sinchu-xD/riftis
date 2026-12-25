/* Starts a program and shows it, and every program that it starts, the date of the world.

   usage: init program argument...

   It watches them with ptrace. A filter stops only the few system calls that ask for the date, use a date or show the
   dates of a file, so everything else runs at full speed. This works for any program, also one without the C library.
   The program gets file descriptor 3. A number of seconds (a C double) written there moves the date from the next
   time on that a program asks for it. */
#define _GNU_SOURCE
#include <elf.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/audit.h>
#include <linux/filter.h>
#include <linux/futex.h>
#include <linux/seccomp.h>
#include <linux/stat.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/ptrace.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/uio.h>
#include <sys/user.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define BILLION 1000000000LL
/* A date that a program gives to a file is stored this many seconds later, far from every real date. So it is known
   from the dates that the system gives, and comes back exactly as it was. */
#define GIVEN (1LL << 40)

typedef struct timespec Time;
typedef struct user_regs_struct Registers;

#if defined(__x86_64__)
#define NUMBER(r) (r).orig_rax
#define STACK(r) (r).rsp
#define RESULT(r) (r).rax
static unsigned long long *argument(Registers *r, int n) {
    unsigned long long *all[] = {&r->rdi, &r->rsi, &r->rdx, &r->r10, &r->r8, &r->r9};
    return all[n];
}
#elif defined(__aarch64__)
#define NUMBER(r) (r).regs[8]
#define STACK(r) (r).sp
#define RESULT(r) (r).regs[0]
static unsigned long long *argument(Registers *r, int n) { return &r->regs[n]; }
#else
#error "only 64-bit x86 and ARM"
#endif

/* The date jumps, so each moment of the real time has its own distance to the date of the world. */
static struct { Time from; long long ahead; } *steps;  /* ahead is in nanoseconds */
static size_t count;
static int orders;  /* where the steps come in */

static int get(pid_t pid, unsigned long long address, void *to, size_t size) {
    struct iovec here = {to, size}, there = {(void *)address, size};
    return process_vm_readv(pid, &here, 1, &there, 1, 0) == (ssize_t)size;
}

static int put(pid_t pid, unsigned long long address, const void *from, size_t size) {
    struct iovec here = {(void *)from, size}, there = {(void *)address, size};
    return process_vm_writev(pid, &here, 1, &there, 1, 0) == (ssize_t)size;
}

static int registers(int request, pid_t pid, Registers *r) {
    struct iovec all = {r, sizeof *r};
    return ptrace(request, pid, NT_PRSTATUS, &all) == 0;
}

static Time moved(Time time, long long by) {
    long long rest = time.tv_nsec + by % BILLION;
    time.tv_sec += by / BILLION + (rest >= BILLION) - (rest < 0);
    time.tv_nsec = rest + (rest < 0 ? BILLION : rest >= BILLION ? -BILLION : 0);
    return time;
}

static int before(Time a, Time b) { return a.tv_sec < b.tv_sec || (a.tv_sec == b.tv_sec && a.tv_nsec < b.tv_nsec); }

/* The date of the world at a real moment. */
static Time shown(Time real) {
    size_t n = count;
    if (real.tv_sec > GIVEN / 2) { real.tv_sec -= GIVEN; return real; }
    while (n > 1 && before(real, steps[n - 1].from)) n--;
    return n ? moved(real, steps[n - 1].ahead) : real;
}

static Time now(void) {
    Time real, tick;
    double step;
    clock_gettime(CLOCK_REALTIME, &real);
    while (read(orders, &step, sizeof step) == sizeof step) {
        if (!(step > -1e11 && step < 1e11)) continue;
        void *more = realloc(steps, (count + 1) * sizeof *steps);
        if (!more) exit(1);
        steps = more;
        /* The clock that dates files moves only every few milliseconds. The step begins with its next move, so that a file
           from just before the step has an earlier date. */
        clock_gettime(CLOCK_REALTIME_COARSE, &tick);
        do clock_gettime(CLOCK_REALTIME_COARSE, &steps[count].from);
        while (steps[count].from.tv_sec == tick.tv_sec && steps[count].from.tv_nsec == tick.tv_nsec);
        steps[count].ahead = (count ? steps[count - 1].ahead : 0) + (long long)(step * 1e9);
        count++;
        clock_gettime(CLOCK_REALTIME, &real);
    }
    return real;
}

/* The number after this word in the entry of a file in /proc that begins with `entry`, or -1. */
static long proc_number(const char *path, const char *entry, const char *word) {
    char line[256];
    long found = -1;
    int inside = !*entry;
    FILE *file = fopen(path, "re");
    while (file && found < 0 && fgets(line, sizeof line, file)) {
        if (*entry && !strncmp(line, "ID: ", 4)) inside = !strcmp(line, entry);
        if (inside && !strncmp(line, word, strlen(word))) found = strtol(line + strlen(word), NULL, 10);
    }
    if (file) fclose(file);
    return found;
}

static int is_date(long clock) { return clock == CLOCK_REALTIME || clock == CLOCK_REALTIME_ALARM || clock == CLOCK_TAI; }

/* Which argument of this call holds dates that the program gives: a moment to wait for, or the dates of a file. Or 0. */
static int date_argument(long number) {
    switch (number) {
    case SYS_mq_timedsend: case SYS_mq_timedreceive: return 4;
    case SYS_futex: return 3;
#ifdef SYS_futex_waitv
    case SYS_futex_waitv: return 3;
#endif
    case SYS_clock_nanosleep: case SYS_timerfd_settime: case SYS_timer_settime: case SYS_utimensat: return 2;
#ifdef SYS_utimes
    case SYS_futimesat: return 2;
    case SYS_utimes: case SYS_utime: return 1;
#endif
    }
    return 0;
}

static int sets_file(long number) {
#ifdef SYS_utimes
    if (number == SYS_futimesat || number == SYS_utimes || number == SYS_utime) return 1;
#endif
    return number == SYS_utimensat;
}

/* Whether this call waits for a moment on the clock of the world, and not for some seconds or on another clock. */
static int waits_for_date(pid_t pid, Registers *r) {
    char path[64], entry[64];
    int first = (int)*argument(r, 0), second = (int)*argument(r, 1), command = second & FUTEX_CMD_MASK;
    switch (NUMBER(*r)) {
    case SYS_mq_timedsend: case SYS_mq_timedreceive: return 1;
    case SYS_futex:
        return command == FUTEX_LOCK_PI || (second & FUTEX_CLOCK_REALTIME && (command == FUTEX_WAIT_BITSET
               || command == FUTEX_WAIT_REQUEUE_PI || command == FUTEX_LOCK_PI2));
#ifdef SYS_futex_waitv
    case SYS_futex_waitv: return is_date((int)*argument(r, 4));
#endif
    case SYS_clock_nanosleep: return second & TIMER_ABSTIME && is_date(first);
    case SYS_timerfd_settime:
        snprintf(path, sizeof path, "/proc/%d/fdinfo/%d", pid, first);
        return second & 1 && is_date(proc_number(path, "", "clockid: "));
    case SYS_timer_settime:
        snprintf(path, sizeof path, "/proc/%d/timers", pid);
        snprintf(entry, sizeof entry, "ID: %d\n", first);
        return second & TIMER_ABSTIME && is_date(proc_number(path, entry, "ClockID: "));
    }
    return 0;
}

/* A call that uses a date gets its own copy of it, below the part of the stack that the program uses. The address of
   the program's own one waits behind the copy, because the registers must not change. */
struct copy { long long part[4]; unsigned long long original; };
#define COPY(r) ((STACK(r) - 128 - sizeof(struct copy)) & ~15ULL)

/* A call has begun. Returns whether to look again when it ends. */
static int begins(pid_t pid) {
    Registers r;
    Time real = now(), time;
    if (!registers(PTRACE_GETREGSET, pid, &r)) return 0;
    long number = NUMBER(r);
    int clock = number == SYS_clock_gettime, day = number == SYS_gettimeofday, seconds = 0;
#ifdef SYS_time
    seconds = number == SYS_time;
#endif
    if (clock || day || seconds) {  /* answered here, so the call itself is left out */
        unsigned long long address = *argument(&r, clock), zone = day ? *argument(&r, 1) : 0;
        int none[2] = {0, 0}, good = 1;
        time = shown(real);
        long long result = seconds ? time.tv_sec : 0;
        if (day) time.tv_nsec /= 1000;
        if (address || clock) good = put(pid, address, &time, seconds ? sizeof time.tv_sec : sizeof time);
        if (zone) good &= put(pid, zone, none, sizeof none);
        RESULT(r) = good ? result : -EFAULT;
#if defined(__x86_64__)
        NUMBER(r) = -1;
#else
        int no_call = -1;
        struct iovec all = {&no_call, sizeof no_call};
        ptrace(PTRACE_SETREGSET, pid, NT_ARM_SYSTEM_CALL, &all);
#endif
        registers(PTRACE_SETREGSET, pid, &r);
        return 0;
    }
    int n = date_argument(number), wait = n && !sets_file(number);
    if (!n) return 1;  /* it shows the dates of a file */
    if (wait && !waits_for_date(pid, &r)) return 0;
    struct copy copy = {.original = *argument(&r, n)};
    size_t size = sizeof copy.part;
    if (wait && number != SYS_timerfd_settime && number != SYS_timer_settime) size = sizeof(Time);
#ifdef SYS_utime
    if (number == SYS_utime) size = sizeof(Time);
#endif
    if (!copy.original || !get(pid, copy.original, copy.part, size)) return 0;  /* no date, or the call itself fails */
    if (wait) {
        long long *moment = copy.part + (size == sizeof copy.part ? 2 : 0);  /* a timer has its interval first */
        time = (Time){moment[0], moment[1]};
        if ((!time.tv_sec && !time.tv_nsec) || time.tv_nsec < 0 || time.tv_nsec >= BILLION) return 0;
        time = moved(time, count ? -steps[count - 1].ahead : 0);
        if (time.tv_sec < 0) time = (Time){0, 1};  /* long over */
        moment[0] = time.tv_sec, moment[1] = time.tv_nsec;
    } else if (size == sizeof(Time)) {  /* utime has only seconds */
        copy.part[0] += GIVEN, copy.part[1] += GIVEN;
    } else {  /* "now" and "leave it" are in the other two parts, and then the system does not look at these */
        copy.part[0] += GIVEN, copy.part[2] += GIVEN;
    }
    if (!put(pid, COPY(r), &copy, sizeof copy)) return 0;
    *argument(&r, n) = COPY(r);
    return registers(PTRACE_SETREGSET, pid, &r);
}

static void ends(pid_t pid) {
    Registers r;
    if (!registers(PTRACE_GETREGSET, pid, &r)) return;
    int n = date_argument(NUMBER(r));
    if (n) {
        struct copy copy;
        if (*argument(&r, n) == COPY(r) && get(pid, COPY(r), &copy, sizeof copy)) {
            *argument(&r, n) = copy.original;
            registers(PTRACE_SETREGSET, pid, &r);
        }
        return;
    }
    if ((long long)RESULT(r)) return;  /* it failed */
    if (NUMBER(r) == SYS_statx) {
        struct statx found;
        struct statx_timestamp *all[] = {&found.stx_atime, &found.stx_btime, &found.stx_ctime, &found.stx_mtime};
        unsigned masks[] = {STATX_ATIME, STATX_BTIME, STATX_CTIME, STATX_MTIME};
        if (!get(pid, *argument(&r, 4), &found, sizeof found)) return;
        for (int i = 0; i < 4; i++) if (found.stx_mask & masks[i]) {
            Time time = shown((Time){all[i]->tv_sec, all[i]->tv_nsec});
            all[i]->tv_sec = time.tv_sec, all[i]->tv_nsec = time.tv_nsec;
        }
        put(pid, *argument(&r, 4), &found, sizeof found);
        return;
    }
    struct stat found;
    unsigned long long address = *argument(&r, NUMBER(r) == SYS_newfstatat ? 2 : 1);
    if (!get(pid, address, &found, sizeof found)) return;
    found.st_atim = shown(found.st_atim), found.st_mtim = shown(found.st_mtim), found.st_ctim = shown(found.st_ctim);
    put(pid, address, &found, sizeof found);
}

/* The system gives each new program a shortcut to the time that needs no call. Without its address, programs make the call. */
static void take_shortcut(pid_t pid) {
    Registers r;
    unsigned long long word[2], address;
    if (!registers(PTRACE_GETREGSET, pid, &r)) return;
    address = STACK(r) + 8;  /* behind the number of arguments: the arguments, 0, the environment, 0, pairs */
    for (int zeros = 0; zeros < 2; address += 8) {
        if (!get(pid, address, word, 8)) return;
        zeros += !word[0];
    }
    for (; get(pid, address, word, 16) && word[0] != AT_NULL; address += 16)
        if (word[0] == AT_SYSINFO_EHDR) {
            word[0] = AT_IGNORE;
            put(pid, address, word, 8);
        }
}

#define LOAD(what) BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, what))
#define IF(value, otherwise_skip) BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, value, 0, otherwise_skip)
#define DO(what) BPF_STMT(BPF_RET | BPF_K, what)
#define STOP DO(SECCOMP_RET_TRACE)
#define RUN DO(SECCOMP_RET_ALLOW)
#define WATCH(call) IF(SYS_##call, 1), STOP

static int watch_calls(void) {
    struct sock_filter rules[] = {
        LOAD(nr),
        IF(SYS_clock_gettime, 10), LOAD(args[0]),
            IF(CLOCK_REALTIME, 1), STOP, IF(CLOCK_REALTIME_COARSE, 1), STOP,
            IF(CLOCK_REALTIME_ALARM, 1), STOP, IF(CLOCK_TAI, 1), STOP, RUN,
        IF(SYS_futex, 7), LOAD(args[1]),
            BPF_JUMP(BPF_JMP | BPF_JSET | BPF_K, FUTEX_CLOCK_REALTIME, 0, 1), STOP,
            BPF_STMT(BPF_ALU | BPF_AND | BPF_K, FUTEX_CMD_MASK), IF(FUTEX_LOCK_PI, 1), STOP, RUN,
        WATCH(gettimeofday), WATCH(newfstatat), WATCH(fstat), WATCH(statx), WATCH(utimensat), WATCH(clock_nanosleep),
        WATCH(timerfd_settime), WATCH(timer_settime), WATCH(mq_timedsend), WATCH(mq_timedreceive),
#ifdef SYS_futex_waitv
        WATCH(futex_waitv),
#endif
#ifdef SYS_utimes
        WATCH(time), WATCH(stat), WATCH(lstat), WATCH(futimesat), WATCH(utimes), WATCH(utime),
#endif
        /* These show the real date as well, and hardly any program uses them. */
        IF(SYS_adjtimex, 1), DO(SECCOMP_RET_ERRNO | EPERM), IF(SYS_clock_adjtime, 1), DO(SECCOMP_RET_ERRNO | EPERM),
        RUN,
    };
    struct sock_fprog program = {sizeof rules / sizeof *rules, rules};
    return prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) == 0 && prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, &program) == 0;
}

int main(int argc, char **argv) {
    int gate[2], order[2], status;
    char byte = 0;
    if (argc < 2 || pipe2(gate, O_CLOEXEC) || pipe2(order, O_CLOEXEC | O_NONBLOCK)) return 2;
    pid_t first = fork(), pid;
    if (first < 0) return 2;
    if (!first) {
        close(gate[1]);
        if (read(gate[0], &byte, 1) != 1 || !watch_calls() || dup2(order[1], 3) != 3) _exit(2);
        execvp(argv[1], argv + 1);
        _exit(127);
    }
    orders = order[0];
    close(order[1]);
    if (ptrace(PTRACE_SEIZE, first, 0, PTRACE_O_TRACESYSGOOD | PTRACE_O_TRACESECCOMP | PTRACE_O_TRACEEXEC | PTRACE_O_TRACEFORK
               | PTRACE_O_TRACEVFORK | PTRACE_O_TRACECLONE | PTRACE_O_EXITKILL) || write(gate[1], &byte, 1) != 1) {
        perror("the programs cannot be watched");
        return 2;  /* the first program ends as well, because its gate closes */
    }
    while ((pid = waitpid(-1, &status, __WALL)) > 0 || errno == EINTR) {
        if (pid < 0) continue;
        if (!WIFSTOPPED(status)) {
            if (pid == first) return WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
            continue;
        }
        int sign = WSTOPSIG(status), event = status >> 16, request = PTRACE_CONT, deliver = 0;
        if (sign == (SIGTRAP | 0x80)) ends(pid);
        else if (event == PTRACE_EVENT_SECCOMP) request = begins(pid) ? PTRACE_SYSCALL : PTRACE_CONT;
        else if (event == PTRACE_EVENT_EXEC) take_shortcut(pid);
        else if (event == PTRACE_EVENT_STOP) request = sign == SIGTRAP ? PTRACE_CONT : PTRACE_LISTEN;  /* a new or a paused program */
        else if (!event) deliver = sign;
        ptrace(request, pid, 0, deliver);  /* it may be gone already */
    }
    return 2;
}
