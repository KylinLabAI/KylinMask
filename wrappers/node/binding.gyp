{
  "targets": [
    {
      "target_name": "kylinmask",
      "sources": ["native/kylinmask.cc"],
      "include_dirs": [
        "<!@(node -p \"require('node-addon-api').include\")",
        "../../core/include"
      ],
      "libraries": ["<!@(node -e \"const p=require('path'),os=require('os');const d=process.env.KYLINMASK_LIB_DIR||'../../target/release';const base=p.resolve(d);if(os.platform()==='win32'){process.stdout.write(p.join(base,'kylinmask.dll.lib').replace(/\\\\/g,'/'));}else{process.stdout.write('-L'+base+' -lkylinmask');}\")"],
      "cflags": ["-std=c++17"],
      "cflags_cc": ["-std=c++17"],
      "defines": ["NAPI_CPP_EXCEPTIONS"],
      "xcode_settings": {
        "MACOSX_DEPLOYMENT_TARGET": "10.15",
        "OTHER_CPLUSPLUSFLAGS": ["-std=c++17", "-fexceptions"]
      },
      "msvs_settings": {
        "VCCLCompilerTool": { "ExceptionHandling": 1 }
      }
    }
  ]
}
