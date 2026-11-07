{
  "targets": [
    {
      "target_name": "kylinmask",
      "sources": ["native/kylinmask.cc"],
      "include_dirs": [
        "<!@(node -p \"require('node-addon-api').include\")",
        "<(module_root_dir)/include",
        "../../core/include",
        "<(module_root_dir)/../include"
      ],
      # KYLINMASK_LIB_DIR is injected by BOTH node build paths (scripts/local.py
      # lib_env() and scripts/package_bindings.py pack_node()), so the fallback
      # inside `libraries` only fires for a bare `node-gyp` run. Its platform-slug
      # mapping must stay identical to scripts/local.py:_host_platform(), the
      # single source for that mapping (Engine §4.2); gyp cannot import Python,
      # so the mapping is mirrored here rather than shared.
      #
      # A′ (V-4②): the wrapper is published at <version>/ts/, so the ASSEMBLED
      # version root is ONE LEVEL UP — the core lib lives at ../lib/<slug> and the
      # headers at ../include. Those are tried FIRST, then the legacy bundled
      # layout (lib/<slug>, from when one package carried every platform's core),
      # then the repo build tree. Without the ../ entries a consumer build cannot
      # find the core once the store assembles the version directory.
      "libraries": ["<!@(node -e \"const p=require('path'),os=require('os'),fs=require('fs');const env=process.env.KYLINMASK_LIB_DIR;let d;if(env){d=p.resolve(env);}else{var arch=os.arch()==='arm64'?'arm64':'x64';var slug=os.platform()==='win32'?'windows-'+arch:os.platform()==='darwin'?'darwin-'+arch:'linux-'+arch;var cwd=process.cwd();var candidates=[p.resolve(cwd,'..','lib',slug),p.resolve(cwd,'lib',slug),p.resolve(cwd,'..','..','build',slug,'release','stage','lib')];d=candidates.find(function(c){return fs.existsSync(c);})||candidates[candidates.length-1];}const base=p.resolve(d);if(os.platform()==='win32'){process.stdout.write(p.join(base,'kylinmask.dll.lib').split(require('path').sep).join('/'));}else{process.stdout.write('-L'+base+' -lkylinmask');}\")"],
      "cflags": ["-std=c++17"],
      # node-addon-api runs with NAPI_CPP_EXCEPTIONS, but node-gyp's common.gypi
      # compiles addons with -fno-exceptions; without re-enabling it the Linux/mac
      # build fails inside napi.h ("exception handling disabled"). MSVC ignores
      # cflags and uses ExceptionHandling below.
      "cflags_cc": ["-std=c++17", "-fexceptions"],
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
