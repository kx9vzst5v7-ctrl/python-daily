# 학습용 실행기. 화면에서 넘어온 코드를 실행하고 결과를 JSON으로 돌려준다
import ast, builtins, io, json, sys, traceback, copy, contextlib

LIMIT = 20000


class Out(io.StringIO):
    def write(self, s):
        if self.tell() < LIMIT:
            super().write(s)
        return len(s)


def plain(v):
    """numpy 숫자를 파이썬 숫자로 바꿔 np.int64(3)처럼 보이지 않게 한다"""
    if type(v).__module__ == "numpy" and hasattr(v, "item") and getattr(v, "ndim", 1) == 0:
        return v.item()
    if type(v) in (list, tuple):
        return type(v)(plain(x) for x in v)
    if type(v) is dict:
        return {plain(k): plain(x) for k, x in v.items()}
    return v


def view(v):
    pd = sys.modules.get("pandas")
    if pd is not None and isinstance(v, pd.Series):
        v = v.to_frame(v.name if v.name is not None else "값")
    if pd is not None and isinstance(v, pd.DataFrame):
        show = lambda x: None if not isinstance(x, (list, dict, tuple)) and pd.isna(x) else str(x)
        cols = ([", ".join(map(str, v.index.names))] if v.index.name else [""]) + [str(c) for c in v.columns]
        h = v.head(50)
        return {"cols": cols, "rows": [[str(i)] + [show(x) for x in r] for i, r in zip(h.index, h.itertuples(index=False, name=None))], "n": len(v)}
    r = repr(plain(v))
    return {"text": r if len(r) <= 3000 else r[:3000] + " ..."}


def same(a, b):
    pd = sys.modules.get("pandas")
    if pd is not None:
        for t, f in ((pd.DataFrame, pd.testing.assert_frame_equal), (pd.Series, pd.testing.assert_series_equal)):
            if isinstance(b, t):
                if not isinstance(a, t):
                    return False
                if all(x.index.name is None and pd.api.types.is_integer_dtype(x.index) for x in (a, b)):
                    a, b = a.reset_index(drop=True), b.reset_index(drop=True)
                try:
                    f(a, b, check_dtype=False, check_names=False, check_index_type=False)
                    return True
                except AssertionError:
                    return False
        if isinstance(a, (pd.DataFrame, pd.Series)):
            return False
    if isinstance(b, bool) != isinstance(a, bool):
        return False
    if isinstance(b, float) or isinstance(a, float):
        try:
            return bool(abs(a - b) < 1e-6)
        except TypeError:
            return False
    if isinstance(b, (list, tuple)):
        return type(a) is type(b) and len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    try:
        return bool(a == b)
    except Exception:
        return False


def err(e):
    line = None
    if isinstance(e, SyntaxError):
        line = e.lineno
        msg = e.msg
    else:
        for f in traceback.extract_tb(e.__traceback__):
            if f.filename == "<code>":
                line = f.lineno
        msg = str(e)
    return {"type": type(e).__name__, "msg": msg, "line": line}


def execute(code, pre="", stdin=""):
    ns = {"__name__": "__main__"}
    out = Out()
    feed = iter(stdin.split("\n") if stdin else [])

    def inp(prompt=""):
        out.write(str(prompt))
        try:
            return next(feed)
        except StopIteration:
            raise EOFError("EOF when reading a line") from None

    keep = builtins.input
    builtins.input = inp
    val = None
    try:
        with contextlib.redirect_stdout(out):
            if pre:
                exec(pre, ns)
            tree = ast.parse(code, "<code>")
            last = tree.body.pop() if tree.body and isinstance(tree.body[-1], ast.Expr) else None
            exec(compile(tree, "<code>", "exec"), ns)
            if last is not None:
                val = eval(compile(ast.Expression(last.value), "<code>", "eval"), ns)
    except BaseException as e:
        return ns, out.getvalue(), None, err(e)
    finally:
        builtins.input = keep
    return ns, out.getvalue(), val, None


def figures():
    """그린 그래프를 PNG로 바꿔 돌려주고 닫는다"""
    plt = sys.modules.get("matplotlib.pyplot")
    if plt is None:
        return []
    import base64
    imgs = []
    for n in plt.get_fignums()[:6]:
        b = io.BytesIO()
        plt.figure(n).savefig(b, format="png", dpi=110, bbox_inches="tight")
        imgs.append(base64.b64encode(b.getvalue()).decode())
    plt.close("all")
    return imgs


def tidy(s):
    return "\n".join(x.rstrip() for x in s.strip().split("\n"))


def free(code, pre="", stdin=""):
    ns, out, val, e = execute(code, pre, stdin)
    imgs = figures()
    if type(val).__module__.startswith("matplotlib") or isinstance(val, (list, tuple)) and val and type(val[0]).__module__.startswith("matplotlib"):
        val = None
    return json.dumps({"out": out, "err": e, "imgs": imgs, "val": None if val is None else view(val)}, ensure_ascii=False)


def run_tests(ns, tests):
    got = []
    for t in tests:
        try:
            with contextlib.redirect_stdout(Out()):
                got.append((eval(compile(t, "<test>", "eval"), ns), None))
        except BaseException as x:
            got.append((None, err(x)))
    return got


def check(code, ans, tests, pre=""):
    figures()
    ns, out, _, e = execute(code, pre)
    if e:
        return json.dumps({"out": out, "err": e, "ok": False, "imgs": figures()}, ensure_ascii=False)
    # 정답 코드를 실행하기 전에 내 결과와 그래프를 먼저 챙긴다
    mine = run_tests(ns, tests)
    imgs = figures()
    good, want, _, e2 = execute(ans, pre)
    assert e2 is None, e2
    if not tests:
        return json.dumps({"ok": tidy(out) == tidy(want), "out": out, "want": want, "imgs": imgs}, ensure_ascii=False)
    res = []
    for t, (m, x), (w, _) in zip(tests, mine, run_tests(good, tests)):
        if x:
            res.append({"t": t, "ok": False, "err": x, "want": view(w)})
        else:
            res.append({"t": t, "ok": same(m, w), "mine": view(m), "want": view(w)})
    figures()
    return json.dumps({"ok": all(r["ok"] for r in res), "out": out, "res": res, "imgs": imgs}, ensure_ascii=False)


def setup_pandas():
    import pandas as pd
    pd.set_option("display.unicode.east_asian_width", True, "display.width", 200)


def setup_plot(font):
    import os, warnings
    os.environ["MPLBACKEND"] = "agg"
    import matplotlib
    from matplotlib import font_manager
    import matplotlib.pyplot as plt
    font_manager.fontManager.addfont(font)
    plt.rcParams.update({"font.family": ["NanumGothic", "DejaVu Sans"], "axes.unicode_minus": False, "figure.figsize": (6, 3.8), "font.size": 12, "axes.spines.top": False, "axes.spines.right": False, "axes.prop_cycle": matplotlib.cycler(color=["#1f5eff", "#8c8f99", "#0b2a7a", "#8fb0ff"])})
    warnings.filterwarnings("ignore", message=".*non-interactive.*")
    warnings.filterwarnings("ignore", category=matplotlib.MatplotlibDeprecationWarning)
