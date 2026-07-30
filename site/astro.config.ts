import { defineConfig } from "astro/config";
import { sites } from "./build/sites-vite-plugin";

const siteUrl =
  process.env.SITE_URL?.trim() ||
  "https://otdzen-buyer-guide.tinatsntx.chatgpt.site";

export default defineConfig({
  site: siteUrl,
  output: "static",
  outDir: "./dist/client",
  trailingSlash: "never",
  build: {
    format: "directory",
  },
  vite: {
    plugins: [sites()],
  },
});
