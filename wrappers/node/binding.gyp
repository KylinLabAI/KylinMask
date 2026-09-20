{
  "targets": [
    {
      "target_name": "kylinmask",
      "sources": ["native/kylinmask.cc"],
      "include_dirs": [
        "<!@(node -p \"require('node-addon-api').include\")",
        "<(module_root_dir)/include",
        "../../core/include"
      ],
      # KYLINMASK_LIB_DIR is injected by BOTH node build paths (scripts/local.py
      # lib_env() and scripts/package_bindings.py pack_node()), so the fallback
      # inside `libraries` only fires for a bare `node-gyp` run. Its platform-slug
      # mapping must stay identical to scripts/local.py:_host_platform(), the
      # single source for that mapping (Engine §4.2); gyp cannot import Python,
      # so the mapping is mirrored here rather than shared. The published npm
      # package bundles every platform's core lib under lib/<platform>/, so the
      # fallback first tries that (consumer `npm install` builds the addon from
      # these), then the repo build tree.
      "libraries": ["<!@(node -e \"const p=require('path'),os=require('os'),fs=require('fs');const env=process.env.KYLINMASK_LIB_DIR;let d;if(env){d=p.resolve(env);}else{var arch=os.arch()==='arm64'?'arm64':'x64';var slug=os.platform()==='win32'?'windows-'+arch:os.platform()==='darwin'?'darwin-'+arch:'linux-'+arch;var bundled=p.resolve(process.cwd(),'lib',slug);d=fs.existsSync(bundled)?bundled:p.resolve(process.cwd(),'../../build',slug,'release/stage/lib');}const base=p.resolve(d);if(os.platform()==='win32'){process.stdout.write(p.join(base,'kylinmask.dll.lib').split(require('path').sep).join('/'));}else{process.stdout.write('-L'+base+' -lkylinmask');}\")"],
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
