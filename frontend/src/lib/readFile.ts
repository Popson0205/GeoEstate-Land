/** A chosen file's text (DXF is text). */
export function readText(file: File): Promise<string> {
  if (typeof file.text === "function") return file.text();
  return new Promise((ok, bad) => { const r = new FileReader(); r.onload = () => ok(String(r.result)); r.onerror = () => bad(r.error); r.readAsText(file); });
}
export const MAX_DXF = 15_000_000;

/** A chosen file as base64, for any plan format (DWG and zipped shapefiles are binary). */
export function readBase64(file: File): Promise<string> {
  return new Promise((ok, bad) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result).split(",")[1] ?? "");
    r.onerror = () => bad(r.error);
    r.readAsDataURL(file);
  });
}
export const PLAN_FORMATS = ".dwg,.dxf,.zip,.shp,.geojson,.json,.kml,.csv,.txt";
