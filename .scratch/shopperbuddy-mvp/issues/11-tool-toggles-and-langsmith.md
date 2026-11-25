# 11: Tool toggles and LangSmith

**What to build:** The developer can switch each of the 11 tools on or off in the config file, and every agent run is traced in LangSmith with personal details redacted.

**Blocked by:** 07

**Status:** done (tests/test_tool_switches_and_tracing.py)

- [ ] Each tool has an enabled flag in config; disabled tools are not offered to the model
- [ ] LangSmith tracing on when its key is set, off otherwise
- [ ] Traces show router choice, tool calls and results
- [ ] Tests: a disabled tool is never called
