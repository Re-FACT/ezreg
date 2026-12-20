#####################################################################
# A script to run tests with a given list of tasks
#####################################################################
import os
from os.path import dirname, abspath
import argparse
import logging
import subprocess
import tarfile
import yaml
import re
import time
from datetime import timedelta
import datetime
import threading
from pathlib import Path
import ezreg_script_writer
import ezreg_tool_manager
import ezreg_path_manager
import ezreg_task_manager
import ezreg_job_manager
import ezreg_report_manager
import ezreg_task_selection

#####################################################################
# Error codes
#####################################################################
error_codes = {"SUCCESS": 0, "ERROR": 1, "FILE_ERROR": 2}

#####################################################################
# Initialize logger
#####################################################################
def setup_logging(log_file=None, log_mode="both"):
    handlers = []

    # Terminal output
    if not log_file or log_mode == "both":
        handlers.append(logging.StreamHandler(sys.stdout))

    # File output
    if log_file:
        log_path = Path(log_file)
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            handlers.append(logging.FileHandler(log_path, mode="w"))
        except OSError as e:
            print(f"Failed to create log file '{log_path}': {e}", file=sys.stderr)
            sys.exit(error_codes["FILE_ERROR"])
        handlers.append(logging.FileHandler(log_file, mode="w"))

    logging.basicConfig(
        level=logging.INFO,
        format="[%(levelname)s] %(message)s",
        handlers=handlers,
        force=True
    )

#####################################################################
# Generate the runtime script
def generate_run_script_fpath(fdir, fname):
    return os.path.join(os.path.abspath(fdir), fname)

#####################################################################
# Generate the runtime script based on a given template and task settings
def generate_run_script_file(run_script_fpath, task_mgr, task_idx, subtask_idx):
    # Log runtime
    start_time = time.time()
    num_err = 0
    logging.info("Writing run script file '" + str(run_script_fpath) + "'...")

    script_writer = ezreg_script_writer.EzRegScriptWriter()
    # Set template file
    script_tmpl_file_abspath = task_mgr.subtask_template_path(task_idx, subtask_idx)
    script_writer.set_template_file(script_tmpl_file_abspath)
    # Add variables to replace
    for slrv_name in task_mgr.subtask_single_line_replace_variables(task_idx, subtask_idx):
        script_writer.add_single_line_replace_variable(
            slrv_name, task_mgr.subtask_single_line_replace_value(task_idx, subtask_idx, slrv_name)
        )
    for mlrv_name in task_mgr.subtask_multi_line_replace_variables(task_idx, subtask_idx):
        script_writer.add_multi_line_replace_variable(
            mlrv_name, task_mgr.subtask_multi_line_replace_value(task_idx, subtask_idx, mlrv_name)
        )

    # Output to file
    os.makedirs(os.path.dirname(run_script_fpath), exist_ok=True)
    script_writer.write(run_script_fpath)

    end_time = time.time()
    time_diff = timedelta(seconds=(end_time - start_time))

    time_str = "Write runtime script file took " + str(time_diff)
    logging.info(time_str)

    return num_err


##################################################################
# Main function
##################################################################
if __name__ == "__main__":
    # Execute when the module is not initialized from an import statement

    # Parse the options and apply sanity checks
    parser = argparse.ArgumentParser(description="Run regression tests with a given task list ")
    parser.add_argument(
        "--path_config",
        required=True,
        help="A yaml file contains a list of root paths to be used in task configuration file",
    )
    parser.add_argument(
        "--tut_config", required=True, help="A yaml file contains a list of tools under tests"
    )
    parser.add_argument(
        "--task", required=True, help="A yaml file contains a list of tasks to test"
    )
    parser.add_argument(
        "--root_dir",
        required=True,
        help="Root directory to apply on [ROOT_PATH] variable in all the configuraiton files",
    )
    parser.add_argument(
        "--log_file",
        type=str,
        default=None,
        help="Specify a log file to which all the messages will be outputted to. If not specified, no log file will be created",
    )
    parser.add_argument(
        "--log_mode",
        choices=["file", "both"],
        default="both",
        help="Output to file only or both terminal and file. Can be [ file | both ]. In file mode, all the outputs will be save in the log file and nothing shown in terminal."
    )
    parser.add_argument(
        "--task_select",
        default=ezreg_task_selection.ALL_TASK_SELECTED,
        help="Pick the single task to be run. Useful for debugging. The format is [task1,task2,task3]. By default, all tasks are selected",
    )
    parser.add_argument(
        "--new_thread_wait_time",
        type=int,
        default="1",
        help="Specify the waiting time before starting a new thread (unit: second)",
    )
    parser.add_argument(
        "--j", type=int, default=2, help="Specify maximum number of jobs to be run in parallel"
    )
    parser.add_argument(
        "--runtime_dirname",
        type=str,
        default="_ezreg_",
        help="Specify the prefix of the runtime directory to be created",
    )
    parser.add_argument(
        "--dryrun",
        action="store_true",
        help="Perform dry-run without running program. Useful for debugging.",
    )
    parser.add_argument(
        "--parse_report_only",
        action="store_true",
        help="Skip all the jobs to run testcases and directly start from report parsing. Must have required testcases run successfully before starting this",
    )
    parser.add_argument(
        "--check_qor", action="store_true", help="Check Quality-of-Result after each test"
    )
    parser.add_argument(
        "--qor_report",
        default="qor.csv",
        help="A spreadsheet contains QoR for all the testcases that have been accomplished",
    )
    parser.add_argument("--create_golden", action="store_true", help="Update golden QoR files")
    # TODO: generatei HTML format report or other format
    # parser.add_argument("--report", help="Output status report")

    args = parser.parse_args()
    setup_logging(args.log_file, args.log_mode)

    num_errors = 0

    # Read tool configuration
    tut_mgr = ezreg_tool_manager.EzRegToolManager()
    tut_mgr.load(args.tut_config)
    # Early exit condition: when no test case is listed
    if tut_mgr.empty():
        logging.info("No tool under test found. Exiting...")
        exit(error_codes["ERROR"])
    # Read common settings on paths
    path_mgr = ezreg_path_manager.EzRegPathManager()
    path_mgr.set_root_dir(args.root_dir)
    path_mgr.load(args.path_config)

    # Read task configuration
    task_mgr = ezreg_task_manager.EzRegTaskManager()
    # load keywords
    for pvar in path_mgr.path_vars():
        pvar_name = path_mgr.path_var_name(pvar)
        pval = path_mgr.path_value(pvar)
        task_mgr.add_replace_keyword(pvar_name, pval)
        tut_mgr.add_replace_keyword(pvar_name, pval)
    # Now load from Yaml
    task_mgr.load(args.task)

    # Early exit condition: when no test case is listed
    if task_mgr.empty():
        logging.info("No test case found. Exiting...")
        exit(error_codes["SUCCESS"])

    logging.info(f"Found {task_mgr.num_tasks()} tasks")
    # Preload task selection
    t_sel = ezreg_task_selection.EzRegTaskSelection()
    for t_idx in task_mgr.tasks():
        for st_idx in task_mgr.subtasks(t_idx):
            t_name = task_mgr.subtask_job_name_str(t_idx, st_idx)
            t_sel.add_predefined_task(t_name)
    t_sel.read_task_selection_str(args.task_select)
    # Report a stats for selected jobs
    logging.info(f"Selected {t_sel.num_selected()}/{t_sel.total()} tasks")
    # Configure job manager
    job_mgr = ezreg_job_manager.EzRegJobManager()
    # Load common settings
    job_mgr.set_new_thread_wait_time(args.new_thread_wait_time)

    # Initialize report manager
    rpt_mgr = ezreg_report_manager.EzRegReportManager()

    # Add jobs one by one
    for task_id in task_mgr.tasks():
        task_name = task_mgr.task_name(task_id)
        # Walk through subtasks
        for stask_id in task_mgr.subtasks(task_id):
            stask_name = task_mgr.subtask_name(task_id, stask_id)
            job_name_str = task_mgr.subtask_job_name_str(task_id, stask_id)
            job_name = task_mgr.subtask_job_name(task_id, stask_id)
            # Bypass the task which is not selected
            if not t_sel.is_selected(job_name_str):
                continue
            if not task_mgr.subtask_enable(task_id, stask_id):
                logging.info(f"Bypass job '{job_name_str}' as it is disabled by user")
                continue
            job_mgr.create_job(job_name, task_mgr.subtask_expect_failure(task_id, stask_id))
            curr_rundir = task_mgr.subtask_workspace(task_id, stask_id)
            job_mgr.set_rundir(job_name, curr_rundir)
            # generate run script
            curr_tool = task_mgr.subtask_tut(task_id, stask_id)
            curr_run_script_fpath = generate_run_script_fpath(
                curr_rundir, tut_mgr.runtime_script(curr_tool)
            )
            num_errors += generate_run_script_file(
                curr_run_script_fpath, task_mgr, task_id, stask_id
            )
            job_mgr.set_job_run_script(job_name, curr_run_script_fpath)
            # generate log file path
            curr_run_log_fpath = generate_run_script_fpath(
                curr_rundir, tut_mgr.runtime_log(curr_tool)
            )
            job_mgr.set_job_log(job_name, curr_run_log_fpath)
            job_mgr.set_job_log_in_args(job_name, tut_mgr.log_in_args(curr_tool))
            # Config the tool, binary and args for the current job
            cust_args = {}
            cust_args[ezreg_tool_manager.RUNTIME_SCRIPT_KEYWORD] = [
                str(os.path.abspath(curr_run_script_fpath))
            ]
            cust_args[ezreg_tool_manager.RUNTIME_LOG_KEYWORD] = [
                str(os.path.abspath(curr_run_log_fpath))
            ]
            curr_tool_bin = tut_mgr.binary_path(curr_tool)
            curr_tool_args = tut_mgr.tool_args(curr_tool, cust_args)
            # configure tool args to job mgr
            job_mgr.set_tool(job_name, curr_tool, curr_tool_bin, curr_tool_args)
            # Configure job pass checks
            for ichk in task_mgr.subtask_pass_checks(task_id, stask_id):
                chk_fmetric = task_mgr.subtask_pass_check_requirement_file(task_id, stask_id, ichk)
                job_mgr.add_job_log_error_patterns(job_name, chk_fmetric)
            # Set job dependencies
            for job_dep in task_mgr.subtask_dependencies(task_id, stask_id):
                job_mgr.add_job_dependency(job_name, job_dep)
            # Register output reports in report manager
            rpt_idx = rpt_mgr.create_report_task(
                job_name_str, task_mgr.subtask_expect_failure(task_id, stask_id)
            )
            for ichk in task_mgr.subtask_qor_checks(task_id, stask_id):
                chk_ftype = task_mgr.subtask_qor_check_file_type(task_id, stask_id, ichk)
                chk_fpath = os.path.join(
                    job_mgr.rundir(job_name),
                    task_mgr.subtask_qor_check_file_path(task_id, stask_id, ichk),
                )
                chk_fmetric = task_mgr.subtask_qor_check_requirement_file(task_id, stask_id, ichk)
                rpt_mgr.add_report_file_to_task(rpt_idx, chk_ftype, chk_fpath, chk_fmetric)

    # Run jobs
    run_job_mgr = True
    if args.parse_report_only:
        run_job_mgr = False
    if run_job_mgr:
        job_mgr.run_all(args.j, args.dryrun, True)
        num_errors += job_mgr.num_errors()
        if num_errors:
            logging.info(f"Regression jobs finished with {num_errors} errors")
        else:
            logging.info(f"Regression jobs finished successfully")
    # Check if should early exit
    if args.dryrun:
        logging.info(f"Skip Qor check as dryrun is enabled by user")
        if num_errors == 0:
            exit(error_codes["SUCCESS"])
        else:
            exit(error_codes["ERROR"])
    # Check if should early exit
    if num_errors > 0:
        logging.info(f"Skip Qor check as some testcases already failed")
        exit(error_codes["ERROR"])

    # Parse QoR from resulting files
    rpt_mgr.parse()
    if args.qor_report:
        rpt_mgr.write_stat_to_csv(args.qor_report)
    # Check QoR by comparing to golden results
    if args.check_qor:
        num_diff = 0
        # Get the golden reference
        for task_id in task_mgr.tasks():
            # Each task has a dedicated file for golden stats
            golden_csv = task_mgr.task_golden_result_file(task_id)
            if not golden_csv:
                logging.info(f"Skip checking golden QoR for task '{task_name}' as not required")
                continue
            for stask_id in task_mgr.subtasks(task_id):
                job_name_str = task_mgr.subtask_job_name_str(task_id, stask_id)
                num_diff += rpt_mgr.diff_stat(job_name_str, golden_csv)
        if num_diff == 0:
            logging.info(f"QoR check passed")
        else:
            logging.error(f"QoR failed with {num_diff} errors")
        num_errors += num_diff
    if args.create_golden:
        # Get the golden reference
        for task_id in task_mgr.tasks():
            # Each task has a dedicated file for golden stats
            golden_csv = task_mgr.task_golden_result_file(task_id)
            if not golden_csv:
                logging.info(
                    f"Skip creating/updating golden QoR for task '{task_name}' as not required"
                )
                continue
            logging.info(f"Created/Updated golden QoR for task '{task_name}' under '{golden_csv}'")
            rpt_mgr.write_stat_to_csv(golden_csv, task_mgr.task_name(task_id))

    if num_errors == 0:
        exit(error_codes["SUCCESS"])
    else:
        exit(error_codes["ERROR"])
