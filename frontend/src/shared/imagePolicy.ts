import { appConfig } from "../app/config";

const { formats, maxMiB, maxDimension } = appConfig.images;
const types = Object.keys(formats);
const names = new Intl.ListFormat("sr-Latn", { type: "disjunction" }).format(
  Object.values(formats),
);
export const imageAccept = types.join(",");
export const imageHint = `${names}, do ${maxMiB} MiB i ${maxDimension} × ${maxDimension} piksela.`;

export function imageError(file: Blob): string {
  if (
    !file.size ||
    !types.includes(file.type) ||
    file.size > maxMiB * 1024 * 1024
  )
    return `Izaberite ${names} sliku do ${maxMiB} MiB.`;
  return "";
}
