import { createRoot } from "react-dom/client";
import "@fontsource-variable/inter";
import "./style.css";
import App from "./App";
import { init } from "./data";
const root = createRoot(document.getElementById("root")!);
root.render(<div className="empty">Opening SentinelOps…</div>);
init()
  .then(() => root.render(<App />))
  .catch(() => {
    sessionStorage.removeItem("realm");
    root.render(<App authFailed />);
  });
