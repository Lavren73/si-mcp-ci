package si.edt.mcp.server.settings;
/**
 * Рендер живой страницы формы v8 продуктовым кодом переноса (#1358, ветка issue-1358-server-form-v8).
 *
 * <p>Собирает страницу тем же кодом, что и вкладка настроек: ServerFormV8Page.render(model), где
 * модель — ServerFormV8Wiring.fromSets(...). Ничего не «улучшает»: макет владельца не правится,
 * страница рендерится из его же файла.
 *
 * <p>Запуск: java -cp out FormRenderHarness <уровень> <запретычерез запятую> <выходной файл>
 */
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.LinkedHashSet;
import java.util.Set;

import si.edt.mcp.server.form.ServerFormV8Data;

public final class FormRenderHarness
{
    public static void main(String[] args) throws Exception
    {
        String levelId = args.length > 0 ? args[0] : "all";
        String banned = args.length > 1 ? args[1] : "";
        String out = args.length > 2 ? args[2] : "form.html";

        ToolAccessLevel level = ToolAccessLevel.byId(levelId);
        if (level == null)
        {
            System.out.println("VERDICT=FAIL unknown level: " + levelId);
            System.exit(2);
        }
        Set<String> bans = new LinkedHashSet<String>();
        if (!banned.isEmpty())
        {
            for (String name : banned.split(","))
            {
                if (!name.trim().isEmpty())
                {
                    bans.add(name.trim());
                }
            }
        }

        // Порядок параметров products: (humanDisabled, agentUnchosen, unlisted, toolsetsGranted).
        // Запрет человека и закрытие уровнем — это одно множество закрытых имён (humanDisabled):
        // именно так его собирает вкладка настроек (disabledTools = уровень + пресет + запреты).
        Set<String> closed = new LinkedHashSet<String>(level.getDisabledTools());
        closed.addAll(bans);
        ServerFormV8Data model = ServerFormV8Wiring.fromSets(closed, null, null, false);
        String page = ServerFormV8Page.render(model);

        Path target = Paths.get(out);
        Files.write(target, page.getBytes(StandardCharsets.UTF_8));

        ServerFormV8Data.Counters c = model.counters();
        System.out.println("LEVEL=" + level.getId());
        System.out.println("BANS=" + bans);
        System.out.println("ALLOWED=" + c.allowed());
        System.out.println("FORBIDDEN=" + c.forbidden());
        System.out.println("CLOSED_BY_LEVEL=" + c.closedByLevel());
        System.out.println("CLOSED_BY_PRESET=" + c.closedByPreset());
        System.out.println("AVAILABLE=" + c.available());
        System.out.println("SERVED=" + model.servedTools().size());
        System.out.println("ENTRIES=" + model.entries().size());
        System.out.println("BALANCES=" + c.balances());
        System.out.println("BALANCES_AS_DRAWN=" + c.balancesAsDrawn());
        System.out.println("PAGE_BYTES=" + Files.size(target));
        System.out.println("SERVED_NAMES=" + String.join(",", model.servedTools()));
        // Каталог в формате движка макета (const D = ...) — из него стенд tools/list считает
        // отдаваемый набор сам, независимо от формы и от этой модели.
        System.out.println("CATALOGUE_JSON=" + model.toCatalogueJson());
        System.out.println("VERDICT=OK");
    }
}
