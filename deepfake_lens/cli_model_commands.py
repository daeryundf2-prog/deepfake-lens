from __future__ import annotations

import argparse
from collections.abc import Mapping

from .cli_shared import *
from .cli_value_parsers import _attach_profile_check_observable, _parse_csv

def dispatch_model_commands(args: argparse.Namespace, parsers: Mapping[str, argparse.ArgumentParser]) -> int | None:
    models_parser = parsers["models"]
    tiles_parser = parsers["tiles"]
    if args.command == "model-card":
        payload = write_model_data_card(
            args.out,
            model_path=args.model,
            source_eval_path=args.source_eval,
            benchmark_path=args.benchmark,
            manifest_path=args.manifest,
        )
        if args.md_out:
            write_model_data_card_markdown(args.md_out, payload)
        print(json.dumps({"out": str(args.out), "md_out": str(args.md_out) if args.md_out else "", "version": payload["version"]}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "models":
        if getattr(args, "cache_status", False):
            from .checkpoint_cache import build_cache_status
            print(json.dumps(build_cache_status(), ensure_ascii=False, indent=2))
            return 0
        activate_profile_path = getattr(args, "activate_profile", None)
        if activate_profile_path:
            from .model_runtime_profiles import activate_runtime_profile
            payload = activate_runtime_profile(activate_profile_path, license_accepted=getattr(args, "license_accepted", False))
            print(json.dumps({"activated": payload.get("enabled", False), "profile_status": payload.get("profile_status"), "path": str(activate_profile_path), "blockers": payload.get("activation_blockers", [])}, ensure_ascii=False, indent=2))
            return 0
        activate_stack_path = getattr(args, "activate_stack", None)
        if activate_stack_path:
            from .model_stack_profiles import activate_model_stack_profile
            payload = activate_model_stack_profile(activate_stack_path)
            print(json.dumps({"active_member_count": payload.get("active_member_count", 0), "score_contribution_allowed": payload.get("score_contribution_allowed", False), "claim_ceiling": payload.get("claim_ceiling", "unsupported"), "path": str(activate_stack_path)}, ensure_ascii=False, indent=2))
            return 0
        models_json_out = args.json_out or (args.out if not args.check_profile else None)
        models_check_out = args.check_out or (args.out if args.check_profile else None)
        if args.status:
            payload = write_model_profile_inventory(models_json_out) if models_json_out else build_model_profile_inventory()
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        payload = list_detector_candidates(focus=args.focus, media=args.media)
        if models_json_out:
            write_detector_registry(models_json_out, focus=args.focus, media=args.media)
        if args.profile_out:
            profile = write_runtime_profile(
                args.profile_out,
                args.candidate,
                args.checkpoint or "",
                runtime=args.runtime,
                input_size=args.input_size,
                score_index=args.score_index,
                command_template=args.command_template,
                allow_external_command=args.allow_external_command,
                timeout_seconds=args.timeout_seconds,
            )
            payload["runtime_profile"] = profile
        if args.audio_profile_out:
            audio_profile = write_audio_runtime_profile(
                args.audio_profile_out,
                args.candidate,
                args.checkpoint or "",
                runtime=args.runtime,
                command_template=args.command_template,
                allow_external_command=args.allow_external_command,
                timeout_seconds=args.timeout_seconds,
            )
            payload["audio_runtime_profile"] = audio_profile
        if args.profile_pack_dir:
            payload["profile_pack"] = write_profile_pack(
                args.profile_pack_dir,
                checkpoint_dir=args.checkpoint_dir,
                allow_external_command=args.allow_external_command,
            )
        if args.stack_out:
            stack_models = args.stack_model
            stack_name = args.stack_name
            if not stack_models and args.profile_pack_dir:
                stack_models = build_default_model_stack_specs(args.profile_pack_dir)
                stack_name = "Deepfake Lens hedge_multi_branch local detector stack"
            if not stack_models:
                models_parser.error("--stack-out requires at least one --stack-model")
            payload["model_stack"] = write_model_stack_profile(
                args.stack_out,
                stack_models,
                name=stack_name,
                vote_threshold=args.stack_vote_threshold,
            )
        if args.audio_profile_pack_dir:
            payload["audio_profile_pack"] = write_audio_profile_pack(
                args.audio_profile_pack_dir,
                checkpoint_dir=args.checkpoint_dir,
                allow_external_command=args.allow_external_command,
            )
        if args.runtime_profiles_out:
            payload["runtime_profiles"] = write_runtime_profiles(args.runtime_profiles_out)
        if args.check_profile or args.check_image:
            if args.check_profile and not args.check_image:
                profile_check = (
                    write_model_stack_profile_check(models_check_out, args.check_profile)
                    if models_check_out
                    else validate_model_stack_profile(args.check_profile)
                )
                payload["profile_check"] = profile_check
                _attach_profile_check_observable(payload, profile_check)
            elif not args.check_profile or not args.check_image:
                models_parser.error("--check-profile and --check-image must be used together")
            else:
                profile_check = (
                    write_model_profile_check(models_check_out, args.check_profile, args.check_image)
                    if models_check_out
                    else validate_model_profile(args.check_profile, args.check_image)
                )
                payload["profile_check"] = profile_check
                _attach_profile_check_observable(payload, profile_check)
        if args.adapter_plan_out:
            payload["adapter_plan"] = write_adapter_plan(args.adapter_plan_out, args.candidate, args.checkpoint)
        if args.adapter_matrix_out:
            payload["adapter_matrix"] = write_adapter_matrix(args.adapter_matrix_out)
        if args.validation_suite_out:
            payload["validation_suite"] = write_adapter_validation_suite(
                args.validation_suite_out,
                args.validation_root,
                keys=_parse_csv(args.validation_candidates) if args.validation_candidates else None,
                checkpoint_dir=args.checkpoint_dir,
            )
        if args.zero_shot_plan_out:
            payload["zero_shot_plan"] = write_zero_shot_benchmark_plan(
                args.zero_shot_plan_out,
                args.validation_root,
                keys=_parse_csv(args.validation_candidates) if args.validation_candidates else None,
                checkpoint_dir=args.checkpoint_dir,
                artifact_root=args.zero_shot_artifact_root,
            )
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    if args.command == "train-neural-plan":
        payload = write_neural_training_plan(
            args.folder,
            args.out,
            output_dir=args.output_dir,
            architecture=args.architecture,
            image_size=args.image_size,
            epochs=args.epochs,
            manifest_path=args.manifest,
        )
        artifacts = object_value(payload.get("artifacts"))
        print(json.dumps({"out": str(args.out), "checkpoint": artifacts.get("checkpoint", "")}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "tiles":
        if args.max_side < 16:
            tiles_parser.error("--max-side must be at least 16")
        payload = analyze_image_tiles(args.image, max_side=args.max_side, heatmap_path=args.heatmap_out)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"out": str(args.out), "available": payload["available"], "tile_count": payload["tile_count"]}, ensure_ascii=False, indent=2))
        return 0
    return None
