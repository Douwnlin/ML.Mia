// node brand.mjs electron.exe MIA.exe mia.ico 1.4.0: replaces Electron's icon and names, which Windows shows for
// pinned programs, in the Task Manager and in "Open with".
import {readFileSync, writeFileSync} from "node:fs";
import * as ResEdit from "resedit";

const [, , from, to, ico, version] = process.argv;
const exe = ResEdit.NtExecutable.from(readFileSync(from));
const res = ResEdit.NtExecutableResource.from(exe);
const groups = ResEdit.Resource.IconGroupEntry.fromEntries(res.entries);
const icons = ResEdit.Data.IconFile.from(readFileSync(ico)).icons.map(i => i.data);
for (const g of groups) ResEdit.Resource.IconGroupEntry.replaceIconsForResource(res.entries, g.id, g.lang, icons);
const info = ResEdit.Resource.VersionInfo.fromEntries(res.entries)[0];
const [a, b, c] = version.split(".").map(Number);
info.setFileVersion(a, b, c, 0);
info.setProductVersion(a, b, c, 0);
for (const lang of info.getAllLanguagesForStringValues()) info.setStringValues(lang, {
  ProductName: "MIA", FileDescription: "MIA", InternalName: "MIA", OriginalFilename: "MIA.exe", CompanyName: "MIA", LegalCopyright: "",
  FileVersion: version, ProductVersion: version,
});
info.outputToResourceEntries(res.entries);
res.outputResource(exe);
writeFileSync(to, Buffer.from(exe.generate()));
console.log("icons replaced:", groups.length);
