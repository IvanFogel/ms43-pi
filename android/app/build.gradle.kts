plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "net.ms43pi.app"
    compileSdk = 35

    defaultConfig {
        applicationId = "net.ms43pi.app"
        minSdk = 26
        targetSdk = 35
        versionCode = 10
        versionName = "1.0.0-dev.10"
        vectorDrawables.useSupportLibrary = true
    }
    buildFeatures { compose = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    sourceSets["main"].assets.srcDir(layout.buildDirectory.dir("offlineAssets"))
    packaging { resources.excludes += "/META-INF/{AL2.0,LGPL2.1}" }
}

val offlineAssets by tasks.registering(Exec::class) {
    workingDir = rootDir.parentFile
    commandLine("python3", "tools/assets.py")
    outputs.dir(layout.buildDirectory.dir("offlineAssets"))
    inputs.files("../../tools/assets.py", "../../tools/credits.py", "../../pi/ms43pi/channels.json",
        "../../LICENSE", "../../notices/Apache-2.0.txt", "../../notices/ZXing-NOTICE.txt")
}
tasks.named("preBuild").configure { dependsOn(offlineAssets) }

dependencies {
    implementation(platform("androidx.compose:compose-bom:2025.04.01"))
    implementation("androidx.activity:activity-compose:1.10.1")
    implementation("androidx.lifecycle:lifecycle-viewmodel-ktx:2.8.7")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.7")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-core")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.foundation:foundation")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.10.1")
    implementation("com.journeyapps:zxing-android-embedded:4.3.0")
    implementation("com.google.zxing:core:3.5.3")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20250107")
}
