#
from azure.ai.ml import MLClient, Input, command
from azure.ai.ml.entities import Environment
from azure.identity import DefaultAzureCredential

SUBSCRIPTION_ID = "ab211f7b-463f-4833-9605-d260e596a35a"
RESOURCE_GROUP = "bf84dd0f-28b2-9579-ce46-3a1614334055"
WORKSPACE_NAME = "bf84dd0f28b29579ce463a1614334055"

COMPUTE_NAME = "clusterprdwe-yh7pfx"

INPUT_FOLDER = "azureml:azureml_tough_ice_d8c9ckf678_input_data_input_folder:1"

ml_client = MLClient(
    DefaultAzureCredential(),
    SUBSCRIPTION_ID,
    RESOURCE_GROUP,
    WORKSPACE_NAME,
)

inspect_env = Environment(
    name="inspect_environment",
    description="Environment for inspecting AzureML input folders",
    conda_file="environment.yml",
    image="mcr.microsoft.com/azureml/openmpi4.1.0-ubuntu20.04:latest",
)

registered_env = ml_client.environments.create_or_update(inspect_env)

job = command(
    name="test_read_input_folder",
    display_name="Test read AzureML input folder",
    code="./src",
    command=(
        "python inspect_input.py "
        "--input_folder ${{inputs.input_folder}}"
    ),
    environment=registered_env,
    compute=COMPUTE_NAME,
    inputs={
        "input_folder": Input(
            type="uri_folder",
            path=INPUT_FOLDER,
            mode="ro_mount",
        )
    },
)

submitted_job = ml_client.jobs.create_or_update(
    job,
    experiment_name="radiomics_debug",
)

print("Job inviato.")
print("Studio URL:", submitted_job.studio_url)