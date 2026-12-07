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
      # The native core is resolved from app-owned bundle locations only;
      # no module-location environment variable is consulted.
      # Candidates: the wrapper's staged native/ bundle, the assembled SDK
      # version root, then the repo build bundle for local development.
      "libraries": ["<!@(node -e \"const p=require('path'),os=require('os'),fs=require('fs');var arch=os.arch()==='arm64'?'arm64':'x64';var slug=os.platform()==='win32'?'windows-'+arch:os.platform()==='darwin'?'darwin-'+arch:'linux-'+arch;var cwd=process.cwd();var candidates=[p.resolve(cwd,'native'),p.resolve(cwd,'..','lib',slug),p.resolve(cwd,'..','..','build',slug,'release','stage','lib')];var dir=candidates.find(function(c){return fs.existsSync(p.join(c,os.platform()==='win32'?'kylinmask.dll.lib':(os.platform()==='darwin'?'libkylinmask.dylib':'libkylinmask.so')));});if(!dir){process.stderr.write('kylinmask_unavailable: libkylinmask not found under the app bundle at '+candidates[0]+'\\n');process.exit(1);}if(os.platform()==='win32'){process.stdout.write(p.join(dir,'kylinmask.dll.lib').split(p.sep).join('/'));}else{var base=p.resolve(dir);var token=os.platform()==='darwin'?'@loader_path':String.fromCharCode(36)+'ORIGIN';var rpaths=[token+'/../../native',token+'/../../../lib/'+slug,token+'/../../../../build/'+slug+'/release/stage/lib'].map(function(v){return '-Wl,-rpath,'+v;}).join(' ');process.stdout.write('-L'+base.split(p.sep).join('/')+' -lkylinmask '+rpaths);}\")"],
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
    },
    {
      # Windows resolves a DLL dependency from the addon's own directory.
      # Copy the package-owned core there on every rebuild so local, E2E and
      # installed consumers use the same app-local path without PATH injection.
      "target_name": "stage_native_core",
      "type": "none",
      "dependencies": ["kylinmask"],
      "conditions": [
        ["OS=='win'", {
          "copies": [
            {
              "destination": "<(module_root_dir)/build/Release",
              "files": ["<(module_root_dir)/native/kylinmask.dll"]
            }
          ]
        }]
      ]
    }
  ]
}
