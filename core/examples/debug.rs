use kylinmask::Engine;

fn main() {
    let eng = Engine::default();
    println!("rules: {:?}", eng.rule_names());
    let id = "11010519900307123X";
    println!("idcard only: {:?} -> {:?}", id, eng.mask_text(id));

    // isolate idcard
    let json = r##"{"include_builtin":false,"rules":[{"name":"idcard","enabled":true,"pattern":"(?:[0-9]{15}|[0-9]{17}[0-9Xx])","strategy":{"keep_first":6,"keep_last":4,"mask_char":"*","mask_len":8}}]}"##;
    let e2 = Engine::from_json(json).unwrap();
    println!("isolated idcard: {:?}", e2.mask_text(id));
}
