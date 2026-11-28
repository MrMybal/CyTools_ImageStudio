## CyTools_ImageStudio assistant integration

Read the operation contract from app/CyTool.json or use the local CLI
describe-operation command. In MCP, discover the active operations with
tools/list and pass parameters through their typed input schemas.
Use the authenticated session's task-owned files. Export artifacts required
after the task before finishing it. Read the model's terms and obtain any
required user approval before downloading gated weights.

Public operation identifiers: studio_status, inspect_backend, suggest_models, generate, generate_flux_zml, generate_flux_canny_zml, generate_sd15_zml, inpaint_sd15_zml, restore_image, inspect_workflow, run_workflow, train_lora, download_model, import_model, release_memory, install_engine.
