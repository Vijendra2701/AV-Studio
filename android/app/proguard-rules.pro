-keepattributes *Annotation*, Signature, InnerClasses, EnclosingMethod, RuntimeVisibleAnnotations, RuntimeVisibleParameterAnnotations
-keepclassmembers class * {
    @kotlinx.serialization.Serializable <fields>;
}
-keep interface com.avstudio.core.network.AvStudioApi { *; }
-keep class com.avstudio.core.model.** { *; }
-keep,includedescriptorclasses class com.avstudio.core.model.**$$serializer { *; }
-keep class com.avstudio.app.services.StagedMediaSpec { *; }
-keep class com.avstudio.app.services.StagedMediaSpec$Companion { *; }
-keep class com.avstudio.app.services.SerializableInternetOptions { *; }
-keep class com.avstudio.app.services.SerializableInternetOptions$Companion { *; }
-dontwarn okhttp3.**
-dontwarn retrofit2.**
