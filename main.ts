// Entrypoint for the make.fun grader: copy the bind file to /output.
import { copyFileSync, mkdirSync, chmodSync } from "node:fs";

mkdirSync("/output", { recursive: true });
chmodSync("/output", 0o755);
copyFileSync(new URL("./PREDICTED.json", import.meta.url), "/output/PREDICTED.json");
chmodSync("/output/PREDICTED.json", 0o644);
