import sys
import os

# The wrapper package lives at <repo>/wrappers/python/kylinmask; this test is a
# standalone script under test/integration/python/, so add the wrapper's parent
# dir (three levels up from here) to sys.path.
sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "wrappers", "python"))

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

    # structured (key-based) JSON masking — logger-v1 deny-list profile.
    # Output keys are re-serialized in sorted order: byte-identical to the
    # other language SDKs.
    profile = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "..", "..", "..", "configs", "profiles", "logger-v1.json",
    )
    with open(profile, encoding="utf-8") as f:
        e3 = Engine(f.read())
    assert e3.mask_json('{"token":"abc"}') == '{"token":"***"}'
    assert e3.mask_json(
        '{"user":"alice","session":{"token":"t2"},"note":"call 13812345678"}'
    ) == '{"note":"call 13812345678","session":{"token":"***"},"user":"alice"}'
    assert e3.mask_json('{"secret":{"inner":"data"},"n":3}') == '{"n":3,"secret":"***"}'
    # case-insensitive deny-list + objects nested inside arrays
    assert e3.mask_json(
        '{"user":{"name":"a","API_KEY":"k"},"list":[{"phone":"1"}],"plain":"x"}'
    ) == '{"list":[{"phone":"***"}],"plain":"x","user":{"API_KEY":"***","name":"a"}}'

    # invalid JSON is reported as NULL by the FFI -> RuntimeError
    for bad in ("{not-json}", "{oops"):
        try:
            e3.mask_json(bad)
        except RuntimeError:
            pass
        else:
            raise AssertionError("invalid JSON must raise: %r" % bad)

    # engine WITHOUT a structured config: supported via mask(), unsupported here
    try:
        eng.mask_json('{"token":"abc"}')
    except RuntimeError:
        pass
    else:
        raise AssertionError("engine without structured config must raise")

    s = eng.stats()
    print("stats:", s)
    assert s["total"] >= 3

    print("default_config len:", len(default_config()))
    print("Python SDK smoke test PASSED")


if __name__ == "__main__":
    main()
