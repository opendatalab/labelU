const path = require('path');
const fs = require('fs');

function main() {
  const nextVersion = process.argv[2] || process.env.FRONTEND_VERSION;
  const appPkgJson = require('../package.json');
  const deps = {};

  Object.entries(appPkgJson.dependencies || {}).forEach(([name, version]) => {
    if (name.startsWith('@labelu/')) {
      deps[name] = version;
    }
  });

  const info = {
    version: nextVersion || appPkgJson.version,
    deps,
  };

  const outputDir = path.join(__dirname, '../dist');
  fs.mkdirSync(outputDir, { recursive: true });

  const code = `(function () {\n  window.__frontend = ${JSON.stringify(info, null, 2)};\n})();\n`;
  fs.writeFileSync(path.join(outputDir, 'frontend_version.js'), code, 'utf-8');

  console.log(`Inject frontend info success (version=${info.version})!`);
}

main();
