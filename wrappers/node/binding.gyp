{
  "targets": [
    {
      "target_name": "kylinmask",
      "sources": ["native/kylinmask.cc"],
      "include_dirs": [
        "<!@(node -p \"require('node-addon-api').include\")",
        "../../core/include"
      ],
      "libraries": ["-L<(module_root_dir)/../../target/release", "-lkylinmask"],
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
