import { defineConfig } from "vite";

export default defineConfig({
  define: { "process.env.NODE_ENV": JSON.stringify("production") },
  build: {
    outDir: "../assets/web",
    emptyOutDir: false,
    sourcemap: false,
    cssCodeSplit: false,
    lib: {
      entry: "src/main.tsx",
      name: "RagDevReader",
      formats: ["iife"],
      fileName: () => "ragdev.js",
      cssFileName: "ragdev",
    },
  },
});
