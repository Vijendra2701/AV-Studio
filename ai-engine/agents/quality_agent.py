"""Quality Assurance Agent wrapping FFprobe, DSP, and requested-operation fidelity validation."""

from __future__ import annotations

from pathlib import Path

from av_backend.schemas.editing_plan import EditingPlanSchema
from av_video.quality_checks.qa_inspector import QACheckResult, inspect_rendered_video


class QualityAssuranceAgent:
    """Validates technical quality AND verifies requested edits actually altered the output."""

    def inspect(
        self,
        *,
        output_path: Path,
        plan: EditingPlanSchema,
        ffmpeg_bin: str = "ffmpeg",
        ffprobe_bin: str = "ffprobe",
        expected_srt_path: Path | None = None,
        source_video_path: Path | None = None,
        music_file_path: Path | None = None,
        sfx_paths: list[Path] | None = None,
        broll_paths: list[Path] | None = None,
    ) -> QACheckResult:
        return inspect_rendered_video(
            output_path=output_path,
            plan=plan,
            ffmpeg_bin=ffmpeg_bin,
            ffprobe_bin=ffprobe_bin,
            expected_srt_path=expected_srt_path,
            source_video_path=source_video_path,
            music_file_path=music_file_path,
            sfx_paths=sfx_paths,
            broll_paths=broll_paths,
        )
