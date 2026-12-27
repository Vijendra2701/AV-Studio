-keepattributes *Annotation*
-keepclassmembers class * {
    @kotlinx.serialization.Serializable <fields>;
}
-keep class com.avstudio.core.model.** { *; }
-dontwarn okhttp3.**
-dontwarn retrofit2.**
