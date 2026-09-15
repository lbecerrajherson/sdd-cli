from __future__ import annotations
import json

MANAGED_INSTRUCTIONS = ["AGENTS.md", ".sdd/steering/*.md"]


def merge_opencode_config(existing: str) -> str:
    try:
        data = json.loads(existing) if existing.strip() else {}
    except json.JSONDecodeError as e:
        raise ValueError(f"opencode.json no es JSON valido: {e}") from e
    if not isinstance(data, dict):
        raise ValueError("opencode.json debe contener un objeto JSON")
    data.setdefault("$schema", "https://opencode.ai/config.json")
    instructions = data.get("instructions")
    if instructions is None:
        instructions = []
    if not isinstance(instructions, list) or not all(isinstance(x, str) for x in instructions):
        raise ValueError("opencode.json: `instructions` debe ser una lista de strings")
    for item in MANAGED_INSTRUCTIONS:
        if item not in instructions:
            instructions.append(item)
    data["instructions"] = instructions
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def remove_opencode_config(existing: str) -> tuple[str, bool]:
    try:
        data = json.loads(existing) if existing.strip() else {}
    except json.JSONDecodeError as e:
        raise ValueError(f"opencode.json no es JSON valido: {e}") from e
    if not isinstance(data, dict):
        raise ValueError("opencode.json debe contener un objeto JSON")
    instructions = data.get("instructions")
    changed = False
    if isinstance(instructions, list):
        kept = [x for x in instructions if x not in MANAGED_INSTRUCTIONS]
        changed = len(kept) != len(instructions)
        if kept:
            data["instructions"] = kept
        else:
            data.pop("instructions", None)
    # Keep $schema even when it may originally have been inserted by SDD: it is harmless
    # and we cannot prove ownership without a separate state file.
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n", changed


def opencode_config() -> str:
    return merge_opencode_config("{}")


def opencode_guard_plugin() -> str:
    # OpenCode local plugins are loaded from .opencode/plugins/. This plugin
    # normalizes OpenCode tool events to the same stdin contract used by the
    # SDD core guard, so policy remains in Python rather than being duplicated.
    return r'''// Managed by sdd-cli. Core policy stays in Python; this file only normalizes OpenCode events.
async function runSddHook(directory, event, payload, block = false) {
  const proc = Bun.spawn(["sdd", "hook", event], {
    cwd: directory,
    stdin: "pipe",
    stdout: "pipe",
    stderr: "pipe",
  })
  proc.stdin.write(JSON.stringify(payload))
  proc.stdin.end()
  const [code, stdout, stderr] = await Promise.all([
    proc.exited,
    new Response(proc.stdout).text(),
    new Response(proc.stderr).text(),
  ])
  if (stdout.trim()) console.log(stdout.trim())
  if (block && code === 2) throw new Error(stderr.trim() || "SDD policy blocked this operation")
  if (code !== 0 && code !== 2) console.warn(stderr.trim() || `sdd hook ${event} failed with ${code}`)
}

export const SddGuard = async ({ directory }) => ({
  "tool.execute.before": async (input, output) => {
    await runSddHook(directory, "guard", {
      cwd: directory,
      tool_name: input.tool,
      tool_input: output.args,
    }, true)
  },
  "tool.execute.after": async (input, output) => {
    await runSddHook(directory, "post-tool", {
      cwd: directory,
      tool_name: input.tool,
      tool_input: output.args,
    })
  },
  event: async ({ event }) => {
    if (event?.type === "session.created") {
      await runSddHook(directory, "session-start", { cwd: directory })
    }
  },
})
'''
