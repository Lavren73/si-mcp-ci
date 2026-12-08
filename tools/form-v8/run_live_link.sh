#!/usr/bin/env bash
# Полный прогон живой связи формы v8: продуктовые классы → рендер страницы → браузер → tools/list.
#
# Шаги:
#   1. достать продуктовые классы переноса из ветки issue-1358-server-form-v8 (exact head);
#   2. собрать их обычным javac (OSGi-заглушка — чтобы работал штатный путь «вне OSGi»);
#   3. отрендерить живые страницы продуктовым кодом: уровень safe (рабочий), all, readOnly,
#      и страницу с запретом человека;
#   4. поднять стенд tools/list (набор из серверного реестра) и снять его ответ;
#   5. прогнать pytest в браузере по этим страницам.
#
# Запуск: ./run_live_link.sh
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK="${WORK:-/tmp/audit/v8live}"
REPO="${REPO:-/home/user/si-mcp}"
BRANCH="${BRANCH:-origin/issue-1358-server-form-v8}"
CANON_BRANCH="${CANON_BRANCH:-origin/forms/server-form-v8-20261206}"
MAIN_LEVEL="${MAIN_LEVEL:-safe}"
LEVELS="${LEVELS:-all safe readOnly}"
VICTIM="${VICTIM:-get_edt_version}"
MCP_PORT="${MCP_PORT:-12271}"

mkdir -p "$WORK/src/si/edt/mcp/server/settings" "$WORK/src/si/edt/mcp/server/form" \
         "$WORK/src/org/osgi/framework" "$WORK/out" "$WORK/res/form-v8" "$WORK/logs" "$HERE/logs"

echo "== 1. исходники с exact head =="
for f in settings/ToolCategory settings/ToolAccessLevel settings/ToolProfile \
         form/ServerFormV8Data settings/ServerFormV8Wiring settings/ServerFormV8Page; do
  git -C "$REPO" show "$BRANCH:server/bundles/si.edt.mcp.server/src/si/edt/mcp/server/$f.java" \
    > "$WORK/src/si/edt/mcp/server/$f.java"
done
cp "$HERE/harness/si/edt/mcp/server/settings/FormRenderHarness.java" \
   "$WORK/src/si/edt/mcp/server/settings/FormRenderHarness.java"
cp "$HERE/harness/org_osgi_stub/Bundle.java" "$WORK/src/org/osgi/framework/Bundle.java"
cp "$HERE/harness/org_osgi_stub/FrameworkUtil.java" "$WORK/src/org/osgi/framework/FrameworkUtil.java"
cp "$HERE/harness/org_osgi_stub/Version.java" "$WORK/src/org/osgi/framework/Version.java"
mkdir -p "$WORK/src/org/eclipse/core/runtime"
cp "$HERE/harness/org_osgi_stub/Platform.java" "$WORK/src/org/eclipse/core/runtime/Platform.java"
git -C "$REPO" show "$CANON_BRANCH:docs/макеты/форма-сервера-v8-2026-12-06.html" \
  > "$WORK/res/form-v8/form-v8.html"
git -C "$REPO" rev-parse "$BRANCH" | tee "$WORK/logs/head_sha.txt"
sha256sum "$WORK/res/form-v8/form-v8.html" | tee "$WORK/logs/canon_sha256.txt"

echo "== 2. сборка javac =="
javac -encoding UTF-8 -d "$WORK/out" \
  "$WORK/src/si/edt/mcp/server/settings/ToolCategory.java" \
  "$WORK/src/si/edt/mcp/server/settings/ToolAccessLevel.java" \
  "$WORK/src/si/edt/mcp/server/settings/ToolProfile.java" \
  "$WORK/src/si/edt/mcp/server/form/ServerFormV8Data.java" \
  "$WORK/src/si/edt/mcp/server/settings/ServerFormV8Wiring.java" \
  "$WORK/src/si/edt/mcp/server/settings/ServerFormV8Page.java" \
  "$WORK/src/org/osgi/framework/Bundle.java" \
  "$WORK/src/org/osgi/framework/FrameworkUtil.java" \
  "$WORK/src/org/osgi/framework/Version.java" \
  "$WORK/src/org/eclipse/core/runtime/Platform.java" \
  "$WORK/src/si/edt/mcp/server/settings/FormRenderHarness.java"
echo "BUILD_OK"

echo "== 3. рендер страниц =="
for level in $LEVELS; do
  java -cp "$WORK/out:$WORK/res" si.edt.mcp.server.settings.FormRenderHarness \
    "$level" "" "$WORK/render-$level.html" > "$WORK/logs/render-$level.log"
  echo "-- $level: $(grep -E '^(ALLOWED|FORBIDDEN|CLOSED_BY_LEVEL|CLOSED_BY_PRESET|AVAILABLE|SERVED|ENTRIES|BALANCES)=' "$WORK/logs/render-$level.log" | tr '\n' ' ')"
done
java -cp "$WORK/out:$WORK/res" si.edt.mcp.server.settings.FormRenderHarness \
  "$MAIN_LEVEL" "$VICTIM" "$WORK/render-banned.html" > "$WORK/logs/render-banned.log"
echo "-- запрет $VICTIM ($MAIN_LEVEL): $(grep -E '^(ALLOWED|FORBIDDEN|CLOSED_BY_LEVEL|AVAILABLE|SERVED)=' "$WORK/logs/render-banned.log" | tr '\n' ' ')"

echo "== 4. числа модели в JSON =="
python3 - "$WORK" "$VICTIM" <<'PY'
import json, pathlib, sys
work = pathlib.Path(sys.argv[1]); victim = sys.argv[2]

def parse(path):
    data = {}
    for line in pathlib.Path(path).read_text(encoding="utf-8").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            data[k] = v
    served = [s for s in data.get("SERVED_NAMES", "").split(",") if s]
    return {
        "level": data.get("LEVEL"),
        "allowed": int(data["ALLOWED"]),
        "forbidden": int(data["FORBIDDEN"]),
        "closed_by_level": int(data["CLOSED_BY_LEVEL"]),
        "closed_by_preset": int(data["CLOSED_BY_PRESET"]),
        "available": int(data["AVAILABLE"]),
        "served_count": int(data["SERVED"]),
        "entries": int(data["ENTRIES"]),
        "balances": data.get("BALANCES") == "true",
        "balances_as_drawn": data.get("BALANCES_AS_DRAWN") == "true",
        "served": served,
    }

for level in ("all", "safe", "readOnly"):
    log = work / "logs" / f"render-{level}.log"
    if log.exists():
        model = parse(log)
        (work / f"model-{level}.json").write_text(
            json.dumps(model, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"model-{level}.json: allowed={model['allowed']} forbidden={model['forbidden']} "
              f"level={model['closed_by_level']} preset={model['closed_by_preset']} "
              f"available={model['available']} served={model['served_count']}")

banned = parse(work / "logs" / "render-banned.log")
base = parse(work / "logs" / "render-safe.log")
banned["victim"] = victim
banned["served_before"] = base["served"]
banned["served_after"] = banned["served"]
(work / "model-banned.json").write_text(
    json.dumps(banned, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"model-banned.json: victim={victim} served_before={len(banned['served_before'])} "
      f"served_after={len(banned['served_after'])} forbidden={banned['forbidden']}")

# полный каталог в формате движка макета — из него стенд tools/list считает сам
catalogue = {}
for line in (work / "logs" / "render-safe.log").read_text(encoding="utf-8").splitlines():
    if line.startswith("CATALOGUE_JSON="):
        catalogue = json.loads(line.split("=", 1)[1])
(work / "catalogue.json").write_text(
    json.dumps(catalogue, ensure_ascii=False), encoding="utf-8")
total = sum(len(g["items"]) for g in catalogue.get("g", []))
print(f"catalogue.json: групп={len(catalogue.get('g', []))} инструментов={total}")
PY

echo "== 5. стенд tools/list =="
python3 "$HERE/stand/fake_mcp_tools_list.py" --catalogue "$WORK/catalogue.json" \
  --level "$MAIN_LEVEL" --forbid "" --port "$MCP_PORT" > "$WORK/logs/mcp_stand.log" 2>&1 &
MCP_PID=$!
trap 'kill $MCP_PID 2>/dev/null || true' EXIT
sleep 2
curl -s -X POST "http://127.0.0.1:$MCP_PORT/mcp" -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' > "$WORK/logs/tools_list_response.json"
python3 -c "
import json,sys
d=json.load(open('$WORK/logs/tools_list_response.json'))
tools=d['result']['tools']
json.dump([t['name'] for t in tools], open('$WORK/mcp_names.json','w'), ensure_ascii=False)
print('TOOLS_LIST_COUNT=%d' % len(tools))
"

echo "== 6. pytest по живым страницам (уровень $MAIN_LEVEL) =="
cd "$HERE"
set +e
python3 -m pytest tests_live_link.py -v -p no:cacheprovider \
  --model-json "$WORK/model-$MAIN_LEVEL.json" \
  --rendered "$WORK/render-$MAIN_LEVEL.html" \
  --mcp-names "$WORK/mcp_names.json" \
  --banned-model-json "$WORK/model-banned.json" \
  --banned-rendered "$WORK/render-banned.html" \
  2>&1 | tee "$WORK/logs/pytest-live.log"
CODE=${PIPESTATUS[0]}
set -e
echo "PYTEST_LIVE_EXIT=$CODE"

echo "== 7. запрет человека меняет ответ tools/list (до/после) =="
BEFORE=$(curl -s "http://127.0.0.1:$MCP_PORT/__names")
curl -s -X POST "http://127.0.0.1:$MCP_PORT/mcp" -H 'Content-Type: application/json' \
  -d "{\"jsonrpc\":\"2.0\",\"id\":2,\"method\":\"tools/list/forbid\",\"params\":{\"names\":[\"$VICTIM\"]}}" > /dev/null
AFTER=$(curl -s "http://127.0.0.1:$MCP_PORT/__names")
python3 - "$BEFORE" "$AFTER" "$VICTIM" "$WORK" <<'PYEOF'
import json, pathlib, sys
before = json.loads(sys.argv[1])["names"]; after = json.loads(sys.argv[2])["names"]
victim = sys.argv[3]
work = pathlib.Path(sys.argv[4])
print(f"tools/list до запрета: {len(before)}")
print(f"tools/list после запрета {victim}: {len(after)}")
print(f"жертва в списке после запрета: {victim in after}")
print(f"забрано ровно один: {len(before) - len(after) == 1}")
(work / "tools_list_before_after.json").write_text(json.dumps(
    {"before": before, "after": after, "victim": victim,
     "before_count": len(before), "after_count": len(after)}, ensure_ascii=False, indent=1),
    encoding="utf-8")
PYEOF
exit "$CODE"
