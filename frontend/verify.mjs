import { spawnSync } from "node:child_process";

// Render builds must pass Django tests before collectstatic and migrate.
// Do not inherit any deployment secrets or database connection settings.
if (process.env.RENDER || process.env.RENDER_SERVICE_ID || process.env.RENDER_EXTERNAL_HOSTNAME) {
  const env = { DJANGO_SETTINGS_MODULE: "config.settings.testing", DB_ENGINE: "sqlite" };
  for (const key of ["PATH", "HOME", "LANG", "VIRTUAL_ENV", "LD_LIBRARY_PATH", "PYTHONPATH"]) {
    if (process.env[key]) env[key] = process.env[key];
  }
  for (const args of [["test", "--noinput"], ["makemigrations", "--check", "--dry-run"]]) {
    const result = spawnSync("python", ["manage.py", ...args], { env, stdio: "inherit" });
    if (result.status !== 0) process.exit(result.status ?? 1);
  }
}
