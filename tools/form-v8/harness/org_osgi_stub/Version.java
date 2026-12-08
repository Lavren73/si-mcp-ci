package org.osgi.framework;

/** Заглушка версии OSGi-бандла (используется только toString). */
public final class Version
{
    private final String text;
    public Version(String text) { this.text = text; }
    @Override
    public String toString() { return text; }
}
