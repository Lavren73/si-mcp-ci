package org.eclipse.core.runtime;

/** Заглушка Platform: вне контейнера платформы нет — бросаем RuntimeException, продукт его ловит. */
public final class Platform
{
    private Platform()
    {
    }
    public static org.osgi.framework.Bundle getBundle(String symbolicName)
    {
        throw new IllegalStateException("вне OSGi: платформы нет");
    }
}
