package com.avstudio.app.di

import android.content.Context
import androidx.room.Room
import com.avstudio.app.BuildConfig
import com.avstudio.app.data.local.AvStudioDatabase
import com.avstudio.app.data.local.ProjectCacheDao
import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.android.qualifiers.ApplicationContext
import dagger.hilt.components.SingletonComponent
import javax.inject.Named
import javax.inject.Singleton

@Module
@InstallIn(SingletonComponent::class)
object AppModule {

    @Provides
    @Named("defaultBaseUrl")
    fun provideDefaultBaseUrl(): String = BuildConfig.DEFAULT_API_BASE_URL

    @Provides
    @Singleton
    fun provideDatabase(@ApplicationContext context: Context): AvStudioDatabase {
        return Room.databaseBuilder(
            context,
            AvStudioDatabase::class.java,
            "av_studio_local.db"
        ).addMigrations(
            AvStudioDatabase.MIGRATION_1_2,
            AvStudioDatabase.MIGRATION_2_3,
            AvStudioDatabase.MIGRATION_3_4
        ).build()
    }

    @Provides
    fun provideProjectCacheDao(db: AvStudioDatabase): ProjectCacheDao = db.projectCacheDao()
}
