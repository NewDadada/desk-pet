plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.xiaoban.pet"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.xiaoban.pet"
        minSdk = 26          // TYPE_APPLICATION_OVERLAY 从 8.0 起才有，直接用 26 最省事
        targetSdk = 35
        versionCode = 1
        versionName = "1.0.0"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")       // ServiceCompat / doOnLayout
    implementation("androidx.appcompat:appcompat:1.7.0")  // Activity + Theme
    implementation("androidx.activity:activity-ktx:1.9.3") // registerForActivityResult
}
