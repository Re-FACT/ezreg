# Makefile
SHELL=bash
VERSION_FILE = VERSION.md
TAGGED_COMMIT_FILE = .TAGGED_COMMIT
VERSION_BUMP_TYPE = minor
FORCE_COMMIT_VERSION_UPDATE = off
INFRA_ROOT = ${PWD}/utils/refact_infra/
NUM_JOBS = 2

# Configure python
PYTHON_EXEC=python3
# Cross-platform Python interpreter selection.
# Checks for a local .venv first to ensure isolated dependencies are used
# regardless of shell PATH ordering or OS differences.
ifneq ("$(wildcard .venv/Scripts/python.exe)","")
  # Windows virtual environment path
  PYTHON_EXEC := .venv/Scripts/python.exe
else ifneq ("$(wildcard .venv/bin/python)","")
  # Linux and macOS virtual environment path
  PYTHON_EXEC := .venv/bin/python
else ifeq ($(OS),Windows_NT)
  # Fallback to system Python on Windows (avoids Microsoft Store python3 stub)
  PYTHON_EXEC := python
else
  # Fallback to standard Python 3 on Linux and macOS
  PYTHON_EXEC := python3
endif

# Format executables
PYTHON_FORMAT_EXEC ?= black

# Reg test switches
CHECK_QOR_FLAGS =
ifeq ($(CHECK_QOR), ON)
CHECK_QOR_FLAGS = --check_qor
endif

PARSE_REPORT_ONLY_FLAGS =
ifeq ($(PARSE_REPORT_ONLY), ON)
PARSE_REPORT_ONLY_FLAGS = --parse_report_only
endif

# Test configuration
ifeq ($(OS),Windows_NT)
  # Fallback to system Python on Windows (avoids Microsoft Store python3 stub)
  REG_TEST_TASK := win_quick_test
else
  # Fallback to standard Python 3 on Linux and macOS
  REG_TEST_TASK := quick_test
endif


.SILENT:

# Put it first so that "make" without argument is like "make help".
export COMMENT_EXTRACT

# Put it first so that "make" without argument is like "make help".
help:
	@${PYTHON_EXEC} -c "$$COMMENT_EXTRACT"

update_version:
# Update the patch count in the version number
	echo "======== Bump up patch count in the version number ========"; \
	${PYTHON_EXEC} ${INFRA_ROOT}/scripts/version_updater.py --version_file ${VERSION_FILE} --tagged_commit ${TAGGED_COMMIT_FILE} --force_commit ${FORCE_COMMIT_VERSION_UPDATE}	

release_version:
# Update the patch count in the version number
	echo "======== Bump up release in the version number ========"; \
	${PYTHON_EXEC} ${INFRA_ROOT}/scripts/version_updater.py --version_file ${VERSION_FILE} --tagged_commit ${TAGGED_COMMIT_FILE} --release --bump_type ${VERSION_BUMP_TYPE}	

generate_initial_tagged_commit:
# Create the first version of tagged commit file, used for version update
	git rev-list --max-parents=0 --abbrev-commit HEAD > ${TAGGED_COMMIT_FILE}

format-py:
# Format all the python scripts under this project, excluding submodule and symbolic links
	for f in `find scripts -type f -iname *.py`; \
	do \
	${PYTHON_FORMAT_EXEC} $${f} --line-length 100 || exit 1; \
	done

check-format-py:
# Check if all the python files are in the expected format
	${INFRA_ROOT}/scripts/check-format.sh -py

quick_test:
# Run quick tests. No tool installation required. Focus on dryrun. Check all the outputs in the log file. This test is designed to test the logging mode (only to file)
	echo "==== Quick test ===="
	${PYTHON_EXEC} scripts/run_ezreg_test.py \
	--path_config tests/common/path_config.yml \
	--tut_config tests/common/syn_tool_config.yml \
	--task tests/common/${REG_TEST_TASK}.yml \
	--log_file _test_logs/${REG_TEST_TASK}.log \
	--log_mode file \
	--dryrun \
	--root_dir ${PWD} --j ${NUM_JOBS}

reg_test:
# Run regression tests with pre-installed tools. Use CHECK_QOR=ON to enable qor check
	echo "==== Regression test ===="
	${PYTHON_EXEC} scripts/run_ezreg_test.py \
	--path_config tests/common/path_config.yml \
	--tut_config tests/common/syn_tool_config.yml \
	--task tests/common/${REG_TEST_TASK}.yml ${CHECK_QOR_FLAG} \
	--log_file _test_logs/${REG_TEST_TASK}.log \
	--root_dir ${PWD} --j ${NUM_JOBS}

reg_golden:
# Create golden results for regression tests. Use PARSE_REPORT_ONLY=ON to skip tool run and focus on qor extraction
	echo "==== Regression test ===="
	${PYTHON_EXEC} scripts/run_ezreg_test.py \
	--path_config tests/common/path_config.yml \
	--tut_config tests/common/syn_tool_config.yml \
	--task tests/common/${REG_TEST_TASK}.yml \
	--log_file _test_logs/${REG_TEST_TASK}.log \
	--log_mode both \
	--create_golden ${PARSE_REPORT_ONLY_FLAGS} \
	--root_dir ${PWD} --j ${NUM_JOBS}

doc:
# Compile documentation in HTML format
	cd docs; echo "Enter docs directory"; \
	make html; \
	cd -

# Functions to extract comments from Makefiles
define COMMENT_EXTRACT
import re
with open ('Makefile', 'r' ) as f:
    matches = re.finditer('^([a-zA-Z-_]*):.*\n#(.*)', f.read(), flags=re.M)
    for _, match in enumerate(matches, start=1):
        header, content = match[1], match[2]
        print(f"  {header:10} {content}")
endef
