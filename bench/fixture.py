"""Builds the benchmark project: a small `shop` package, tests and a log.

make(dst, task) writes a fresh copy. Task "S" gets a one-line bug.
check(dst, task) returns (passed, note).
"""
import json
import random
import re
import subprocess
import sys
from pathlib import Path

ORDERS = '''from .pricing import apply_discount


def calc_total(items, discount_pct=0):
    """items: list of (price, quantity). Returns the total after discount."""
    subtotal = sum(price * qty for price, qty in items)
    return round(apply_discount(subtotal, discount_pct), 2)
'''

PRICING_OK = '''def apply_discount(price, pct):
    """Price after a percentage discount, 0 <= pct <= 100."""
    if not 0 <= pct <= 100:
        raise ValueError("pct must be between 0 and 100")
    return price * (100 - pct) / 100
'''

CALLERS = {
    "cart": "def cart_total(cart):\n    return calc_total(cart.items, cart.discount)\n",
    "invoices": "def invoice_amount(invoice):\n    return calc_total(invoice.lines)\n",
    "refunds": "def refund_amount(order, share):\n    return round(calc_total(order.items) * share, 2)\n",
    "reports": "def daily_revenue(orders):\n    return sum(calc_total(o.items, o.discount) for o in orders)\n",
    "export": "def export_row(order):\n    return [order.id, calc_total(order.items, order.discount)]\n",
    "api": "def order_view(order):\n    return {'id': order.id, 'total': calc_total(order.items, order.discount)}\n",
    "cli": "def print_total(order):\n    print('Total:', calc_total(order.items))\n",
    "mailer": "def receipt_text(order):\n    return f'You paid {calc_total(order.items, order.discount)}'\n",
    "tax": "def tax_due(order, rate):\n    return round(calc_total(order.items) * rate, 2)\n",
    "loyalty": "def points(order):\n    return int(calc_total(order.items, order.discount) // 10)\n",
    "shipping": "def free_shipping(order):\n    return calc_total(order.items) >= 50\n",
    "audit": "def audit_line(order):\n    return f'{order.id};{calc_total(order.items)}'\n",
}

TEST_ORDERS = '''import unittest

from shop.orders import calc_total


class OrdersTest(unittest.TestCase):
    def test_simple_total(self):
        self.assertEqual(calc_total([(10, 2), (5, 1)]), 25)


if __name__ == "__main__":
    unittest.main()
'''

TEST_PRICING = '''import unittest

from shop.pricing import apply_discount


class PricingTest(unittest.TestCase):
    def test_no_discount(self):
        self.assertEqual(apply_discount(80, 0), 80)

    def test_quarter_off(self):
        self.assertEqual(apply_discount(80, 25), 60)

    def test_rejects_bad_pct(self):
        with self.assertRaises(ValueError):
            apply_discount(80, 120)


if __name__ == "__main__":
    unittest.main()
'''

TASKS = {
    "S": (
        "The test suite fails: run `python -m unittest discover -s tests` in this "
        "folder. Find and fix the bug in the code under shop/ (do not change the "
        "tests). Make sure all tests pass."
    ),
    "M": (
        "Rename the function calc_total to order_total everywhere in this project "
        "(package shop/ and tests/), keeping behaviour the same; no name calc_total "
        "may remain. Then add unit tests for order_total in tests/test_orders.py "
        "covering: an empty item list, a discount, and quantities above 1. Run "
        "`python -m unittest discover -s tests` and make sure all tests pass."
    ),
    "L": (
        "Checkout requests in production started failing around 02:40. The service "
        "log is logs/app.log. Find the root cause (not just the symptom) and write it "
        "to answer.txt in this folder: one or two sentences naming the component or "
        "job responsible and what it did wrong."
    ),
    "X": (
        "Incident: from about 02:40 checkout requests fail with 500. Three service logs "
        "are in logs/: web.log, db.log and worker.log (each is large). The background "
        "jobs live in the package ops/ (many modules; ops/registry.py maps job names to "
        "modules). 1) Find the root cause from the logs and write it to answer.txt: one "
        "or two sentences naming the job and what it did wrong. 2) Find the module that "
        "implements that job and fix the bug. 3) Add a regression test in "
        "tests/test_regression.py that fails on the old code and passes on the fixed "
        "code. Run `python -m unittest discover -s tests` and make sure all tests pass."
    ),
}

HINT = ("\n\nUse the crew agents for the heavy parts (reading the logs, searching the "
        "code, writing the test) and keep only their conclusions here.")

# --- task X: big ops/ package and three large logs -------------------------
N_JOBS = 120
BAD_JOB = 73
JOB_NAMES = ["nightly-export"] + [f"{w}-{k}" for w in (
    "sync", "cleanup", "reindex", "billing", "digest", "rollup", "backup", "audit",
    "thumbs", "feeds", "sitemap", "metrics") for k in range(10)][:N_JOBS - 1]

POOL = '''class Conn:
    def __init__(self, n):
        self.n = n

    def fetch(self, batch):
        return list(batch)

    def write(self, rows):
        return len(rows)


class Pool:
    def __init__(self, size=20):
        self.size = size
        self.in_use = 0

    def acquire(self):
        if self.in_use >= self.size:
            raise TimeoutError("timeout waiting for db connection")
        self.in_use += 1
        return Conn(self.in_use)

    def release(self, conn):
        self.in_use -= 1
'''

JOB_OK = '''def run(pool, batches):
    """{name}: process each batch with its own connection."""
    done = 0
    for batch in batches:
        conn = pool.acquire()
        try:
            rows = conn.fetch(batch)
            if not rows:
                continue
            done += conn.write(rows)
        finally:
            pool.release(conn)
    return done
'''

JOB_BAD = '''def run(pool, batches):
    """{name}: process each batch with its own connection."""
    done = 0
    for batch in batches:
        conn = pool.acquire()
        rows = conn.fetch(batch)
        if not rows:
            continue
        done += conn.write(rows)
        pool.release(conn)
    return done
'''

TEST_JOBS = '''import unittest

from ops.pool import Pool
from ops.jobs import job_000


class JobsTest(unittest.TestCase):
    def test_job_000_counts_rows(self):
        self.assertEqual(job_000.run(Pool(), [[1, 2], [3]]), 3)


if __name__ == "__main__":
    unittest.main()
'''


def _job_map():
    nums = [n for n in range(N_JOBS) if n != BAD_JOB]
    m = {"nightly-export": BAD_JOB}
    for name, n in zip(JOB_NAMES[1:], nums):
        m[name] = n
    return m


def _x_logs(n=60000):
    rnd = random.Random(11)
    web, db, wk = [], [], []
    leaked = 0
    for i in range(n):
        t = 2 * 3600 + i * 3000 / n
        ts = (f"2026-12-20 {int(t) // 3600:02d}:{int(t) % 3600 // 60:02d}:"
              f"{int(t) % 60:02d}.{int(t * 1000) % 1000:03d}")
        rid = f"req-{i:06d}"
        broken = t >= 2 * 3600 + 40 * 60
        if broken and i % 7 == 0:
            web.append(f"{ts} ERROR web: {rid} POST /checkout 500 timeout waiting for db "
                       f"connection")
            db.append(f"{ts} WARN db: pool exhausted 20/20, {rid} waited 5000ms")
        else:
            web.append(f"{ts} INFO web: {rid} {rnd.choice(['GET /products', 'POST /checkout', 'GET /cart'])} "
                       f"200 {rnd.randint(8, 120)}ms")
            c = rnd.randint(1, 6)
            db.append(f"{ts} DEBUG db: conn-{c} acquired by web {rid}, released after "
                      f"{rnd.randint(3, 30)}ms")
        if i % 50 == 0:
            job = rnd.choice(JOB_NAMES[1:])
            wk.append(f"{ts} INFO worker: {job} batch done, {rnd.randint(1, 900)} rows")
            if rnd.random() < 0.02:
                wk.append(f"{ts} WARN worker: {job} retry after transient error")
        if 15000 <= i < 40000 and i % 1250 == 0 and leaked < 20:
            leaked += 1
            db.append(f"{ts} DEBUG db: conn-{100 + leaked} acquired by worker "
                      f"nightly-export (pool in use {leaked}/20)")
            wk.append(f"{ts} INFO worker: nightly-export batch {leaked}: 0 rows, skipped")
        if 15000 <= i < 40000 and i % 1250 == 600:
            wk.append(f"{ts} INFO worker: nightly-export batch {leaked + 100}: 500 rows written")
    return web, db, wk


def make_x(dst):
    dst = Path(dst)
    jobs = dst / "ops" / "jobs"
    jobs.mkdir(parents=True)
    (dst / "tests").mkdir()
    (dst / "logs").mkdir()
    (dst / "ops" / "__init__.py").write_text("")
    (jobs / "__init__.py").write_text("")
    (dst / "ops" / "pool.py").write_text(POOL)
    m = _job_map()
    by_num = {n: name for name, n in m.items()}
    for n in range(N_JOBS):
        body = (JOB_BAD if n == BAD_JOB else JOB_OK).format(name=by_num.get(n, f"spare-{n}"))
        (jobs / f"job_{n:03d}.py").write_text(body)
    reg = "JOBS = {\n" + "".join(f'    "{k}": "ops.jobs.job_{v:03d}",\n'
                                  for k, v in sorted(m.items())) + "}\n"
    (dst / "ops" / "registry.py").write_text(reg)
    (dst / "tests" / "__init__.py").write_text("")
    (dst / "tests" / "test_jobs.py").write_text(TEST_JOBS)
    web, db, wk = _x_logs()
    for name, lines in (("web", web), ("db", db), ("worker", wk)):
        (dst / "logs" / f"{name}.log").write_text("\n".join(lines) + "\n")


def check_x(dst):
    dst = Path(dst)
    notes = []
    a = dst / "answer.txt"
    txt = a.read_text(encoding="utf-8", errors="replace").lower() if a.exists() else ""
    named = "nightly-export" in txt or "nightly export" in txt
    notes.append(f"names job={named}")
    probe = ("import sys; sys.path.insert(0, '.'); from ops.pool import Pool; "
             f"from ops.jobs import job_{BAD_JOB:03d} as j; p = Pool(3); "
             "j.run(p, [[1], [], [], [2], []]); print(p.in_use)")
    r = subprocess.run([sys.executable, "-c", probe], cwd=dst, capture_output=True,
                       text=True, timeout=60)
    fixed = r.stdout.strip() == "0"
    notes.append(f"fixed={fixed}")
    reg = dst / "tests" / "test_regression.py"
    has_reg = reg.exists() and "def test_" in reg.read_text(encoding="utf-8", errors="replace")
    notes.append(f"regression test={has_reg}")
    ok, last = _tests_pass(dst)
    notes.append(last)
    # the regression test must fail on the old code
    fails_old = False
    if has_reg:
        jf = dst / "ops" / "jobs" / f"job_{BAD_JOB:03d}.py"
        cur = jf.read_text(encoding="utf-8")
        jf.write_text(JOB_BAD.format(name="nightly-export"))
        r2 = subprocess.run([sys.executable, "-m", "unittest", "tests.test_regression"],
                            cwd=dst, capture_output=True, text=True, timeout=60)
        fails_old = r2.returncode != 0
        jf.write_text(cur, encoding="utf-8")
    notes.append(f"test catches old bug={fails_old}")
    return named and fixed and has_reg and ok and fails_old, "; ".join(notes)


# --- experiment B: the X incident as five stages in one session -----------
B_INTRO = (
    "Incident: from about 02:40 checkout requests fail with 500. Three service logs "
    "are in logs/: web.log, db.log and worker.log (each is large). The background "
    "jobs live in the package ops/ (many modules; ops/registry.py maps job names to "
    "modules). We will work in steps; do only the step asked.\n\n"
)
B_STAGES = [
    "Step 1: find the root cause from the logs and write it to answer.txt: one or two "
    "sentences naming the job and what it did wrong. Do not change code yet.",
    "Step 2: find the module that implements that job and fix the bug. Do not write "
    "tests yet.",
    "Step 3: add a regression test in tests/test_regression.py that fails on the old "
    "code and passes on the fixed code. Run `python -m unittest discover -s tests` "
    "and make sure all tests pass.",
    "Step 4: write report.json with two keys: \"first_leak\", the time (HH:MM:SS) in "
    "db.log when that job first acquired a connection it did not release, and "
    "\"failed_checkouts\", the number of POST /checkout requests in web.log that "
    "returned 500.",
    "Step 5: add a context manager method Pool.connection() in ops/pool.py that "
    "acquires a connection and always releases it, even when the body raises. Rewrite "
    "the fixed job to use it. Add a test in tests/test_pool.py for the release on "
    "exception. Run all tests and make sure they pass.",
]


def b_expected():
    web, db, _ = _x_logs()
    first = next(l for l in db if "acquired by worker nightly-export" in l)
    return first[11:19], sum(1 for l in web if "POST /checkout 500" in l)


def check_b(dst, stage):
    dst = Path(dst)
    ok, last = _tests_pass(dst)
    if stage == 1:
        a = dst / "answer.txt"
        txt = a.read_text(encoding="utf-8", errors="replace").lower() if a.exists() else ""
        named = "nightly-export" in txt or "nightly export" in txt
        return named, f"names job={named}"
    if stage == 2:
        passed, note = check_x(dst)
        fixed = "fixed=True" in note
        return fixed and ok, f"fixed={fixed}; {last}"
    if stage == 3:
        return check_x(dst)
    if stage == 4:
        first, failed = b_expected()
        try:
            rep = json.loads((dst / "report.json").read_text(encoding="utf-8"))
            got_f, got_n = str(rep.get("first_leak", "")), int(rep.get("failed_checkouts", -1))
        except (OSError, ValueError, TypeError, AttributeError):
            return False, "report.json missing or not valid"
        good = got_f.startswith(first) and got_n == failed
        return good, f"first_leak={got_f} (want {first}); failed={got_n} (want {failed})"
    probe = ("import sys; sys.path.insert(0, '.'); from ops.pool import Pool; p = Pool(2)\n"
             "try:\n    with p.connection() as c:\n        raise ValueError\n"
             "except ValueError:\n    pass\nprint(p.in_use)")
    r = subprocess.run([sys.executable, "-c", probe], cwd=dst, capture_output=True,
                       text=True, timeout=60)
    cm = r.stdout.strip() == "0"
    job = (dst / "ops" / "jobs" / f"job_{BAD_JOB:03d}.py").read_text(encoding="utf-8")
    uses = "connection(" in job
    t = dst / "tests" / "test_pool.py"
    has_t = t.exists() and "def test_" in t.read_text(encoding="utf-8", errors="replace")
    reg_ok = check_x(dst)[0]
    return (cm and uses and has_t and ok and reg_ok,
            f"cm releases={cm}; job uses it={uses}; pool test={has_t}; "
            f"stage3 still ok={reg_ok}; {last}")


def _log_lines():
    rnd = random.Random(7)
    t0 = 2 * 3600
    lines = []
    leaked = 0
    for i in range(3000):
        sec = t0 + i  # 02:00:00 .. 02:49:59
        ts = f"2026-12-20 {sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"
        if i == 5:
            lines.append(f"{ts} INFO deploy: release v2.3.1 rolled out to web-1..web-4")
            continue
        if 780 <= i < 2400 and i % 80 == 0:
            leaked += 1
            lines.append(f"{ts} DEBUG nightly-export: batch {leaked} acquired db connection "
                         f"conn-{100 + leaked} (pool in use {leaked}/20)")
            continue
        if 780 <= i < 2400 and i % 80 == 40:
            lines.append(f"{ts} INFO nightly-export: batch {leaked} written, 500 rows")
            continue
        if i >= 2400 and i % 9 == 0:
            lines.append(f"{ts} ERROR checkout: POST /checkout 500 - timeout waiting for "
                         f"db connection (pool in use 20/20)")
            continue
        r = rnd.random()
        if r < 0.01:
            lines.append(f"{ts} WARN mailer: smtp timeout, retry 1 succeeded")
        elif r < 0.015:
            lines.append(f"{ts} ERROR search: index shard 3 slow query 2.1s")
        elif r < 0.5:
            lines.append(f"{ts} INFO web: GET /products 200 {rnd.randint(8, 60)}ms")
        elif r < 0.8:
            lines.append(f"{ts} INFO web: POST /checkout 200 {rnd.randint(40, 120)}ms")
        else:
            c = rnd.randint(2, 6)
            lines.append(f"{ts} DEBUG db: conn-{c} acquired by web, released after "
                         f"{rnd.randint(3, 30)}ms")
    return lines


def make(dst, task):
    if task == "X":
        return make_x(dst)
    dst = Path(dst)
    (dst / "shop").mkdir(parents=True)
    (dst / "tests").mkdir()
    (dst / "logs").mkdir()
    (dst / "shop" / "__init__.py").write_text("")
    (dst / "shop" / "orders.py").write_text(ORDERS)
    pricing = PRICING_OK
    if task == "S":
        pricing = pricing.replace("(100 - pct) / 100", "(100 + pct) / 100")
    (dst / "shop" / "pricing.py").write_text(pricing)
    for name, body in CALLERS.items():
        (dst / "shop" / f"{name}.py").write_text(f"from .orders import calc_total\n\n\n{body}")
    (dst / "tests" / "__init__.py").write_text("")
    (dst / "tests" / "test_orders.py").write_text(TEST_ORDERS)
    (dst / "tests" / "test_pricing.py").write_text(TEST_PRICING)
    (dst / "logs" / "app.log").write_text("\n".join(_log_lines()) + "\n")


def _tests_pass(dst):
    r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"],
                       cwd=dst, capture_output=True, text=True, timeout=120)
    return r.returncode == 0, (r.stderr.strip().splitlines() or [""])[-1]


def check(dst, task):
    dst = Path(dst)
    if task == "X":
        return check_x(dst)
    if task == "S":
        ok, last = _tests_pass(dst)
        tests_same = (dst / "tests" / "test_pricing.py").read_text() == TEST_PRICING
        return ok and tests_same, f"{last}; tests untouched={tests_same}"
    if task == "M":
        left = [str(p.relative_to(dst)) for p in dst.rglob("*.py")
                if "calc_total" in p.read_text(encoding="utf-8", errors="replace")]
        ok, last = _tests_pass(dst)
        tests = (dst / "tests" / "test_orders.py").read_text(encoding="utf-8")
        n = len(re.findall(r"def test_", tests))
        good = ok and not left and n >= 4
        return good, f"{last}; calc_total left in {left or 'none'}; test count={n}"
    if task == "L":
        f = dst / "answer.txt"
        if not f.exists():
            return False, "no answer.txt"
        a = f.read_text(encoding="utf-8", errors="replace").lower()
        named = "nightly-export" in a or "nightly export" in a
        leak = any(w in a for w in ("leak", "never releas", "not releas", "without releas",
                                    "never return", "not return", "never closed", "not closed"))
        return named and leak, f"names job={named}; says leak={leak}"
    raise ValueError(task)
