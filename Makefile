# GridCast task runner. `make help` lists targets.
# All Python runs through uv against the committed lockfile (--locked fails if it is stale).

UV_RUN := uv run --locked

-include .env  # GRIDCAST_SERVER etc. (git-ignored)
SSH := ssh -i $(HOME)/.ssh/gridcast_deploy $(GRIDCAST_SERVER)

.DEFAULT_GOAL := help
.PHONY: help setup check lint format typecheck test hooks \
        collect gaps collector-install collector-uninstall \
        server-bootstrap server-status server-gaps server-history data-sync \
        data dq validation backtest results figures paper serve

help:  ## Show this help
	@grep -E '^[a-z][a-z -]*:.*## ' $(firstword $(MAKEFILE_LIST)) | awk -F':.*## ' '{printf "  %-20s %s\n", $$1, $$2}'

setup:  ## Create the environment and install git hooks
	uv sync --locked
	$(UV_RUN) pre-commit install

check: lint typecheck test  ## Lint, type-check and test (what CI runs)

lint:  ## Ruff lint + format check
	$(UV_RUN) ruff check .
	$(UV_RUN) ruff format --check .

format:  ## Apply ruff fixes and formatting
	$(UV_RUN) ruff check --fix .
	$(UV_RUN) ruff format .

typecheck:  ## mypy --strict on src/
	$(UV_RUN) mypy

test:  ## pytest with coverage gate (network disabled)
	$(UV_RUN) pytest

hooks:  ## Run every pre-commit hook (incl. gitleaks) on all files
	$(UV_RUN) pre-commit run --all-files

collect:  ## (M1-T3) Run one collector pass now, ignoring cadence (needs network)
	$(UV_RUN) gridcast collect --force

gaps:  ## (M1-T3) Live-collector gap report for the last 7 days
	$(UV_RUN) gridcast gaps --days 7

collector-install:  ## (M1-T3) Install the hourly, AC-power-only LaunchAgent (macOS)
	scripts/collector/install.sh

collector-uninstall:  ## Remove the LaunchAgent (keeps collected data)
	scripts/collector/uninstall.sh

server-bootstrap:  ## Set up / update the production server (idempotent)
	$(SSH) 'bash -s' < scripts/server/bootstrap.sh

server-status:  ## Timers and latest log lines on the server
	$(SSH) 'systemctl list-timers "gridcast-*" --no-pager | head -3; journalctl -u gridcast-collector.service --no-pager -o cat -n 3; journalctl -u gridcast-live.service --no-pager -o cat -n 3'

server-gaps:  ## Gap report from the production collector
	$(SSH) 'cd gridcast && .venv/bin/gridcast gaps --days 7'

RSYNC := rsync -az -e "ssh -i $(HOME)/.ssh/gridcast_deploy"

server-history:  ## Copy Grid Status + weather history (bronze) to the server for the live job
	$(RSYNC) data/bronze/gridstatus data/bronze/_gridstatus.sqlite data/bronze/weather data/bronze/_weather.sqlite $(GRIDCAST_SERVER):gridcast/data/bronze/

data-sync:  ## Mirror the server's IESO bronze + manifest into local data/ (for research)
	$(SSH) 'sqlite3 gridcast/data/bronze/_manifest.sqlite ".backup gridcast/data/bronze/_manifest.snapshot.sqlite"'
	mkdir -p data/bronze/ieso
	$(RSYNC) --delete $(GRIDCAST_SERVER):gridcast/data/bronze/ieso/ data/bronze/ieso/
	$(RSYNC) $(GRIDCAST_SERVER):gridcast/data/bronze/_manifest.snapshot.sqlite data/bronze/_manifest.sqlite.tmp
	rm -f data/bronze/_manifest.sqlite-wal data/bronze/_manifest.sqlite-shm
	mv data/bronze/_manifest.sqlite.tmp data/bronze/_manifest.sqlite

data:  ## (M1) Rebuild all silver tables from bronze
	$(UV_RUN) gridcast silver

dq:  ## (M1-T9) Data-quality report -> docs/results/dq_report.md
	$(UV_RUN) gridcast dq

validation:  ## (M3) Compare frozen models on the validation window -> docs/results/validation.md
	$(UV_RUN) gridcast validation

# Targets below arrive with later milestones; they fail loudly until then.
backtest: validation  ## (M3) Rolling-origin backtest of the frozen models on validation

results:  ## (M2/M3, after G1) RQ1 verdict + validation + RQ2 test window -> docs/results/
	$(UV_RUN) gridcast rq1 --after-g1
	$(UV_RUN) gridcast validation
	$(UV_RUN) gridcast test-window

figures:  ## (M2-T4) Regenerate paper figures -> paper/figures/
	uv run --locked --group figures python scripts/figures/rq1_figures.py
paper:  ## (M7) Build the report PDF and refresh the site's copy and page previews
	cd paper && pdflatex -interaction=nonstopmode -halt-on-error report.tex >/dev/null && \
		pdflatex -interaction=nonstopmode -halt-on-error report.tex >/dev/null && \
		pdflatex -interaction=nonstopmode -halt-on-error report.tex | grep -E "Output written|undefined" ; rm -f report.aux report.log report.out report.toc
	cp paper/report.pdf site/report/GridCast_Technical_Report.pdf
	uv run --no-project --with pypdfium2 --with pillow python scripts/figures/report_previews.py
serve:  ## (M6) Run the API
	@echo "make $@: not implemented yet (milestone M6)"; exit 1
