// Bundle the local PowerPoint companion so the presentation only needs one sibling file.
const fs = require("node:fs");
const path = require("node:path");
const dist = path.join(__dirname, "../dist");
const output = process.argv[2];
if (!output) throw Error("Pass the destination HTML path.");
const template = fs.readFileSync(path.join(dist, "roadshow.html"), "utf8");
const standalone = template.replace('<a href="index.html">', '<a href="https://zoeliang0810-prog.github.io/energyops-video/">')
  .replace(/<script src="([\w.-]+\.js)"><\/script>/g, (_, asset) => {
    const source = fs.readFileSync(path.join(dist, asset), "utf8").replace(/<\/script/gi, "<\\/script");
    return "<script>\n" + source + "\n</script>";
  });
fs.writeFileSync(output, standalone);
