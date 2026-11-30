// The plugins of the build are published to Maven Central as well as to the Gradle Plugin Portal. Central comes
// first, so that an outage of the portal does not stop a build or a release; the portal stays for anything
// Central does not hold.
pluginManagement {
    repositories {
        mavenCentral()
        gradlePluginPortal()
    }
}

rootProject.name = "bankbote-connector"
