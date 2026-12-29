package com.avstudio.app.data.local

import androidx.room.*
import kotlinx.coroutines.flow.Flow

@Entity(tableName = "cached_projects")
data class CachedProjectEntity(
    @PrimaryKey val id: String,
    val title: String,
    val status: String,
    val targetPlatform: String,
    val aspectRatio: String,
    val activeVersionId: String?,
    val updatedAt: String
)

@Entity(tableName = "active_jobs")
data class ActiveJobEntity(
    @PrimaryKey val jobId: String,
    val projectId: String,
    val jobType: String,
    val status: String,
    val stage: String,
    val progressPercent: Double?,
    val message: String,
    val updatedAtEpochMs: Long
)

@Entity(tableName = "upload_checkpoints")
data class UploadCheckpointEntity(
    @PrimaryKey val localId: String,
    val projectId: String,
    val uriString: String,
    val mediaType: String,
    val filename: String,
    val mimeType: String,
    val totalBytes: Long,
    val uploadId: String?,
    val sha256: String?,
    val completed: Boolean
)

@Entity(tableName = "pending_upload_jobs")
data class PendingUploadJobEntity(
    @PrimaryKey val workId: String,
    val projectId: String,
    val title: String,
    val platform: String,
    val aspectRatio: String,
    val brandProfileId: String?,
    val stagedMediaJson: String,
    val instruction: String,
    val inputMode: String,
    val multiClipCount: Int?,
    val internetOptionsJson: String,
    val audioPreference: String,
    val editingStyle: String?,
    val generateYoutubePackage: Boolean,
    val status: String,
    val createdAtEpochMs: Long
)

@Dao
interface ProjectCacheDao {
    @Query("SELECT * FROM cached_projects ORDER BY updatedAt DESC")
    fun observeProjects(): Flow<List<CachedProjectEntity>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertProjects(items: List<CachedProjectEntity>)

    @Query("DELETE FROM cached_projects WHERE id = :id")
    suspend fun deleteProject(id: String)

    @Query("SELECT * FROM active_jobs WHERE status IN ('queued', 'running') ORDER BY updatedAtEpochMs DESC")
    fun observeRunningJobs(): Flow<List<ActiveJobEntity>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertJob(job: ActiveJobEntity)

    @Query("SELECT * FROM upload_checkpoints WHERE projectId = :projectId AND completed = 0")
    suspend fun getPendingUploads(projectId: String): List<UploadCheckpointEntity>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertUploadCheckpoint(item: UploadCheckpointEntity)

    @Query("DELETE FROM active_jobs WHERE projectId = :id")
    suspend fun deleteProjectJobs(id: String)

    @Query("DELETE FROM upload_checkpoints WHERE projectId = :id")
    suspend fun deleteUploadCheckpoints(id: String)

    @Query("DELETE FROM cached_projects")
    suspend fun clearProjects()

    @Query("DELETE FROM active_jobs")
    suspend fun clearJobs()

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertPendingUploadJob(job: PendingUploadJobEntity)

    @Query("SELECT * FROM pending_upload_jobs WHERE workId = :workId LIMIT 1")
    suspend fun getPendingUploadJob(workId: String): PendingUploadJobEntity?

    @Query("SELECT * FROM pending_upload_jobs WHERE status IN ('uploading', 'queued') ORDER BY createdAtEpochMs DESC")
    suspend fun listActivePendingUploadJobs(): List<PendingUploadJobEntity>

    @Query("UPDATE pending_upload_jobs SET status = :status WHERE workId = :workId")
    suspend fun updatePendingUploadStatus(workId: String, status: String)
}

@Database(
    entities = [
        CachedProjectEntity::class,
        ActiveJobEntity::class,
        UploadCheckpointEntity::class,
        PendingUploadJobEntity::class
    ],
    version = 2,
    exportSchema = false
)
abstract class AvStudioDatabase : RoomDatabase() {
    abstract fun projectCacheDao(): ProjectCacheDao

    companion object {
        val MIGRATION_1_2 = object : androidx.room.migration.Migration(1, 2) {
            override fun migrate(db: androidx.sqlite.db.SupportSQLiteDatabase) {
                db.execSQL(
                    """
                    CREATE TABLE IF NOT EXISTS `pending_upload_jobs` (
                        `workId` TEXT NOT NULL PRIMARY KEY,
                        `projectId` TEXT NOT NULL,
                        `title` TEXT NOT NULL,
                        `platform` TEXT NOT NULL,
                        `aspectRatio` TEXT NOT NULL,
                        `brandProfileId` TEXT,
                        `stagedMediaJson` TEXT NOT NULL,
                        `instruction` TEXT NOT NULL,
                        `inputMode` TEXT NOT NULL,
                        `multiClipCount` INTEGER,
                        `internetOptionsJson` TEXT NOT NULL,
                        `audioPreference` TEXT NOT NULL,
                        `editingStyle` TEXT,
                        `generateYoutubePackage` INTEGER NOT NULL,
                        `status` TEXT NOT NULL,
                        `createdAtEpochMs` INTEGER NOT NULL
                    )
                    """.trimIndent()
                )
            }
        }
    }
}
