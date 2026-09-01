import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from kylinmask import Engine, version, default_config


def main():
    print("version:", version())
    eng = Engine()
    assert eng.mask("电话 13812345678") == "电话 138****5678", eng.mask("电话 13812345678")
    assert eng.mask("邮箱 a.b@c.com").endswith("a****@c.com")

    batch = eng.mask_batch(["13812345678", "13900001111"])
    assert batch[0] == "138****5678", batch

    # streaming across a boundary
    st = eng.stream()
    acc = ""
    acc += st.push("A" * 200 + "138")
    acc += st.push("12345678尾")
    acc += st.finish()
    assert "138****5678" in acc, acc
    assert "尾" in acc

    # custom config
    cfg = (
        '{"include_builtin":false,"rules":['
        '{"name":"word","pattern":"SECRET",'
        '"strategy":{"keep_first":0,"keep_last":0,"mask_char":"#","mask_len":6}}]}'
    )
    e2 = Engine(cfg)
    assert e2.mask("this is SECRET data") == "this is ###### data"

    s = eng.stats()
    print("stats:", s)
    assert s["total"] >= 3

    print("default_config len:", len(default_config()))
    print("Python SDK smoke test PASSED")


if __name__ == "__main__":
    main()
