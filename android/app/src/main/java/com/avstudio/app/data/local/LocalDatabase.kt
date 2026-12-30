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
    val completed: Boolean,
    val mediaId: String? = null,
    val lastUploadedChunk: Int = 0,
    val totalChunks: Int = 0,
    val state: String = "PREPARING",
    val attemptCount: Int = 0,
    val updatedAtEpochMs: Long = 0L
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
    val createdAtEpochMs: Long,
    val state: String = "PREPARING",
    val confirmedMediaIdsJson: String = "{}",
    val editingJobId: String? = null,
    val retryCount: Int = 0,
    val errorMessage: String? = null,
    val canRetryEditOnly: Boolean = false,
    val updatedAtEpochMs: Long = 0L,
    val stabilizationMode: String = "auto",
    val qualityEnhancementMode: String = "auto"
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

    @Query("SELECT * FROM upload_checkpoints WHERE projectId = :projectId AND sha256 = :sha256 AND mediaType = :mediaType ORDER BY updatedAtEpochMs DESC LIMIT 1")
    suspend fun getCheckpointBySha(projectId: String, sha256: String, mediaType: String): UploadCheckpointEntity?

    @Query("SELECT * FROM upload_checkpoints WHERE projectId = :projectId AND completed = 1")
    suspend fun getCompletedUploadsForProject(projectId: String): List<UploadCheckpointEntity>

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

    @Query("DELETE FROM upload_checkpoints")
    suspend fun clearUploadCheckpoints()

    @Query("DELETE FROM pending_upload_jobs WHERE projectId = :id")
    suspend fun deletePendingUploadsForProject(id: String)

    @Query("DELETE FROM pending_upload_jobs")
    suspend fun clearPendingUploads()

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertPendingUploadJob(job: PendingUploadJobEntity)

    @Query("SELECT * FROM pending_upload_jobs WHERE projectId = :projectId ORDER BY createdAtEpochMs DESC LIMIT 1")
    fun observePendingUploadForProject(projectId: String): Flow<PendingUploadJobEntity?>

    @Query("SELECT * FROM pending_upload_jobs WHERE workId = :workId LIMIT 1")
    suspend fun getPendingUploadJob(workId: String): PendingUploadJobEntity?

    @Query("SELECT * FROM pending_upload_jobs WHERE projectId = :projectId ORDER BY createdAtEpochMs DESC LIMIT 1")
    suspend fun getLatestPendingUploadForProject(projectId: String): PendingUploadJobEntity?

    @Query("SELECT * FROM pending_upload_jobs WHERE state NOT IN ('COMPLETED', 'CANCELLED') ORDER BY createdAtEpochMs DESC")
    suspend fun listActivePendingUploadJobs(): List<PendingUploadJobEntity>

    @Query("UPDATE pending_upload_jobs SET status = :status, state = :state, updatedAtEpochMs = :updatedAt WHERE workId = :workId")
    suspend fun updatePendingUploadStatus(workId: String, status: String, state: String = status.uppercase(), updatedAt: Long = System.currentTimeMillis())

    @Query(
        "UPDATE pending_upload_jobs SET status = :status, state = :state, confirmedMediaIdsJson = :confirmedMediaIdsJson, " +
            "editingJobId = :editingJobId, retryCount = :retryCount, errorMessage = :errorMessage, " +
            "canRetryEditOnly = :canRetryEditOnly, updatedAtEpochMs = :updatedAt WHERE workId = :workId"
    )
    suspend fun updatePendingUploadDetails(
        workId: String,
        status: String,
        state: String,
        confirmedMediaIdsJson: String,
        editingJobId: String?,
        retryCount: Int,
        errorMessage: String?,
        canRetryEditOnly: Boolean,
        updatedAt: Long = System.currentTimeMillis()
    )
}

@Database(
    entities = [
        CachedProjectEntity::class,
        ActiveJobEntity::class,
        UploadCheckpointEntity::class,
        PendingUploadJobEntity::class
    ],
    version = 4,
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

        val MIGRATION_2_3 = object : androidx.room.migration.Migration(2, 3) {
            override fun migrate(db: androidx.sqlite.db.SupportSQLiteDatabase) {
                db.execSQL("ALTER TABLE `upload_checkpoints` ADD COLUMN `mediaId` TEXT")
                db.execSQL("ALTER TABLE `upload_checkpoints` ADD COLUMN `lastUploadedChunk` INTEGER NOT NULL DEFAULT 0")
                db.execSQL("ALTER TABLE `upload_checkpoints` ADD COLUMN `totalChunks` INTEGER NOT NULL DEFAULT 0")
                db.execSQL("ALTER TABLE `upload_checkpoints` ADD COLUMN `state` TEXT NOT NULL DEFAULT 'PREPARING'")
                db.execSQL("ALTER TABLE `upload_checkpoints` ADD COLUMN `attemptCount` INTEGER NOT NULL DEFAULT 0")
                db.execSQL("ALTER TABLE `upload_checkpoints` ADD COLUMN `updatedAtEpochMs` INTEGER NOT NULL DEFAULT 0")

                db.execSQL("ALTER TABLE `pending_upload_jobs` ADD COLUMN `state` TEXT NOT NULL DEFAULT 'PREPARING'")
                db.execSQL("ALTER TABLE `pending_upload_jobs` ADD COLUMN `confirmedMediaIdsJson` TEXT NOT NULL DEFAULT '{}'")
                db.execSQL("ALTER TABLE `pending_upload_jobs` ADD COLUMN `editingJobId` TEXT")
                db.execSQL("ALTER TABLE `pending_upload_jobs` ADD COLUMN `retryCount` INTEGER NOT NULL DEFAULT 0")
                db.execSQL("ALTER TABLE `pending_upload_jobs` ADD COLUMN `errorMessage` TEXT")
                db.execSQL("ALTER TABLE `pending_upload_jobs` ADD COLUMN `canRetryEditOnly` INTEGER NOT NULL DEFAULT 0")
                db.execSQL("ALTER TABLE `pending_upload_jobs` ADD COLUMN `updatedAtEpochMs` INTEGER NOT NULL DEFAULT 0")
            }
        }

        val MIGRATION_3_4 = object : androidx.room.migration.Migration(3, 4) {
            override fun migrate(db: androidx.sqlite.db.SupportSQLiteDatabase) {
                db.execSQL("ALTER TABLE `pending_upload_jobs` ADD COLUMN `stabilizationMode` TEXT NOT NULL DEFAULT 'auto'")
                db.execSQL("ALTER TABLE `pending_upload_jobs` ADD COLUMN `qualityEnhancementMode` TEXT NOT NULL DEFAULT 'auto'")
            }
        }
    }
}
