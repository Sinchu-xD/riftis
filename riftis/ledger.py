"""Reservations and remaining stock for one run."""
import sqlite3
import weakref


class Ledger:
    def __init__(self, offers):
        self._db = sqlite3.connect(":memory:", autocommit=True, check_same_thread=False)  # the session holds a lock
        weakref.finalize(self, self._db.close)
        self._db.execute("CREATE TABLE stock (seller TEXT PRIMARY KEY, units INTEGER NOT NULL CHECK (units >= 0))")
        self._db.execute("CREATE TABLE receipts (key TEXT PRIMARY KEY, quote TEXT NOT NULL, seller TEXT NOT NULL, "
                         "tick INTEGER NOT NULL, receipt TEXT NOT NULL)")
        self._db.executemany("INSERT INTO stock VALUES (?, ?)", [(o.seller, o.units) for o in offers])

    def reserve(self, key, quote, seller, tick, receipt, refusal):
        """Take one unit. Returns (receipt, error, whether this call changed anything).

        The key check, the stock change and the receipt are one transaction, so a repeated key can never
        take a second unit. `refusal` is why a new reservation would be refused now; a repeat ignores it.
        """
        self._db.execute("BEGIN IMMEDIATE")
        try:
            result = self._reserve(key, quote, seller, tick, receipt, refusal)
            self._db.execute("COMMIT")
            return result
        except BaseException:
            self._db.execute("ROLLBACK")
            raise

    def _reserve(self, key, quote, seller, tick, receipt, refusal):
        earlier = self._db.execute("SELECT quote, receipt FROM receipts WHERE key = ?", (key,)).fetchone()
        if earlier:
            return (earlier[1], None, False) if earlier[0] == quote else (None, "key_already_used", False)
        if refusal:
            return None, refusal, False
        taken = self._db.execute("UPDATE stock SET units = units - 1 WHERE seller = ? AND units > 0", (seller,))
        if not taken.rowcount:
            return None, "out_of_stock", False
        self._db.execute("INSERT INTO receipts VALUES (?, ?, ?, ?, ?)", (key, quote, seller, tick, receipt))
        return receipt, None, True

    def commits(self):
        """(seller, tick) of every reservation that took effect, in order."""
        return self._db.execute("SELECT seller, tick FROM receipts ORDER BY rowid").fetchall()

    def sold_out(self):
        return frozenset(row[0] for row in self._db.execute("SELECT seller FROM stock WHERE units = 0"))
