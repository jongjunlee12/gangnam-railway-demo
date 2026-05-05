import express from "express";
import path from "path";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const app = express();
const port = process.env.PORT || 3000;
const apiBaseUrl = process.env.API_BASE_URL || "";
const mapboxToken = process.env.MAPBOX_TOKEN || "";
const demoPassword = process.env.DEMO_PASSWORD || "";

function requireDemoPassword(req, res, next) {
  if (!demoPassword) return next();
  if (req.path === "/config.js") return next();
  const cookies = Object.fromEntries(
    (req.headers.cookie || "")
      .split(";")
      .map((part) => part.trim().split("="))
      .filter((pair) => pair.length === 2)
  );
  if (cookies.demo_password === encodeURIComponent(demoPassword)) return next();
  const supplied = req.query.pw || req.get("x-demo-password");
  if (supplied === demoPassword) {
    res.cookie("demo_password", demoPassword, {
      httpOnly: true,
      sameSite: "lax",
      secure: req.secure || req.get("x-forwarded-proto") === "https",
      maxAge: 1000 * 60 * 60 * 8
    });
    return next();
  }
  res.status(401).send(`
    <!doctype html>
    <html lang="ko">
      <head>
        <meta charset="utf-8" />
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        <title>시연 접속</title>
        <style>
          body{font-family:system-ui,'Malgun Gothic',sans-serif;background:#0f172a;color:#e2e8f0;display:grid;place-items:center;min-height:100vh;margin:0}
          form{display:flex;gap:8px}
          input,button{font:inherit;padding:12px 14px;border-radius:6px;border:1px solid #334155}
          button{background:#2563eb;color:white;cursor:pointer}
        </style>
      </head>
      <body>
        <form method="get" action="/gangnam_v2.html">
          <input name="pw" type="password" placeholder="접속 비밀번호" autofocus />
          <button type="submit">열기</button>
        </form>
      </body>
    </html>
  `);
}

app.get("/config.js", (_req, res) => {
  res.type("application/javascript").send(
    `window.GANGNAM_CONFIG=${JSON.stringify({ apiBaseUrl, mapboxToken })};`
  );
});

app.use(requireDemoPassword);
app.use(express.static(path.join(__dirname, "public")));

app.get("/", (_req, res) => {
  res.redirect("/gangnam_v2.html");
});

app.listen(port, "0.0.0.0", () => {
  console.log(`web listening on ${port}`);
});
