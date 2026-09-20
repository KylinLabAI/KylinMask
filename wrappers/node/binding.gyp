{
  "targets": [
    {
      "target_name": "kylinmask",
      "sources": ["native/kylinmask.cc"],
      "include_dirs": [
        "<!@(node -p \"require('node-addon-api').include\")",
        "../../core/include"
      ],
      # KYLINMASK_LIB_DIR is injected by BOTH node build paths (scripts/local.py
      # lib_env() and scripts/package_bindings.py pack_node()), so the fallback
      # inside `libraries` only fires for a bare `node-gyp` run. Its platform-slug
      # mapping must stay identical to scripts/local.py:_host_platform(), the
      # single source for that mapping (Engine §4.2); gyp cannot import Python,
      # so the mapping is mirrored here rather than shared.
      "libraries": ["<!@(node -e \"const p=require('path'),os=require('os');const d=process.env.KYLINMASK_LIB_DIR||(function(){var p=require('path'),os=require('os');var arch=os.arch()==='arm64'?'arm64':'x64';var plat=os.platform()==='win32'?'windows-'+arch:os.platform()==='darwin'?'darwin-'+arch:'linux-'+arch;return p.resolve('../../build',plat,'release/stage/lib');})();const base=p.resolve(d);if(os.platform()==='win32'){process.stdout.write(p.join(base,'kylinmask.dll.lib').replace(/\\\\/g,'/'));}else{process.stdout.write('-L'+base+' -lkylinmask');}\")"],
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
