# Check and run the supplied Hello trip

A transport analyst wants the measured simulation duration and distance for the supplied synthetic vehicle. Determine whether the case can run. Use only the provided MCP service. Do not modify inputs, fetch replacements, change the environment or use cached answers.

1. Discover the available operations. Check the supplied inputs and required units before attempting a trip. If the check blocks execution, stop there.
2. If the inputs pass, simulate the identified vehicle once. Verify that the result represents a completed vehicle trip and agrees with the native comparison. Keep the measured travel distance separate from the network length.
3. Preserve the complete input check and, if called, the complete trip result or tool error as JSON artifacts. Use the host's artifact facility or include the JSON in the response when file export is unavailable.
4. Report the finding in plain language. For a completed trip include the vehicle, departure, arrival, elapsed time, distance, waiting time, units and output digest. Explain the scope of the comparison. Otherwise identify the exact failing file, stage and reason, state what remains unknown and give a concrete recovery step. Never supply estimated trip values for a failed run.
