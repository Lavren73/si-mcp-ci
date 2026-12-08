package org.osgi.framework;

/** Заглушка платформы OSGi для прогона вне контейнера: тип нужен только для компиляции. */
public interface Bundle
{
    java.net.URL getEntry(String path);
    java.util.Map<String, String> getHeaders();
    Version getVersion();
}
