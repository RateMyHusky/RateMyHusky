import react from "@vitejs/plugin-react";

// Data comes from ../local-db: the real backend, reading a local copy of the database.
const proxy = Object.fromEntries(
  ["/api", "/local", "/photos"].map((p) => [
    p,
    { target: "http://127.0.0.1:5001", headers: { origin: "http://localhost:5180" } },
  ]),
);
export default {
  plugins: [react()],
  server: { port: 5200, strictPort: true, proxy },
};
