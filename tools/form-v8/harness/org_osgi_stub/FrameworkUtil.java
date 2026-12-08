package org.osgi.framework;

/**
 * Заглушка платформы OSGi: вне контейнера бандла нет, и продуктовый код это предусматривает
 * (ServerFormV8Page.bundle() ловит RuntimeException и читает файл из classpath).
 */
public final class FrameworkUtil
{
    private FrameworkUtil()
    {
    }

    public static Bundle getBundle(Class<?> type)
    {
        throw new IllegalStateException("вне OSGi: бандла нет");
    }
}
