-keepattributes *Annotation*
-keepclassmembers class * {
    @kotlinx.serialization.Serializable <fields>;
}
-keep class com.avstudio.core.model.** { *; }
-keep class com.avstudio.app.services.StagedMediaSpec { *; }
-keep class com.avstudio.app.services.StagedMediaSpec$Companion { *; }
-keep class com.avstudio.app.services.SerializableInternetOptions { *; }
-keep class com.avstudio.app.services.SerializableInternetOptions$Companion { *; }
-dontwarn okhttp3.**
-dontwarn retrofit2.**
