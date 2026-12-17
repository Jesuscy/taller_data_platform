from etl.common.control_repositrory import ControlRepository
import uuid
control_repo = ControlRepository("control_db")

#Get all bronze entities from the control repository
bronze_entities = control_repo.get_bronze_entities()

#For each bronze entity, start a run, perform the ETL process, and end the run
for entity in bronze_entities:
    entity_id = entity['entity_id']
    run_id = str(uuid.uuid4())  # Generate a unique run ID

    try:
        # Start the run in the control repository
        control_repo.start_run(entity_id, run_id)

        # Perform the ETL process for the entity
        

        # (Implement your ETL logic here)

        # End the run in the control repository
        control_repo.end_run(entity_id, run_id)

    except Exception as e:
        # Log any errors that occur during the ETL process
        error_message = str(e)
        control_repo.log_error(entity_id, run_id, error_message)
