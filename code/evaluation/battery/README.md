# Battery Vector Encoding Runbook

Runbook for exporting distinct public item descriptions and precomputing document embeddings on a Colab L4 GPU with Mac verification and counterproof.

Each model produces roughly **30.5 GB** of vector chunks (`float32`, ~9.93M rows). Over `colab download`, transfers run at roughly **5 MB/s** (~1.7 hours per model).

## Model Battery

| Model | Revision | Document prefix | Query prefix | Extra | Stack |
|---|---|---|---|---|---|
| `intfloat/multilingual-e5-base` | `d13f1b27baf31030b7fd040960d60d909913633f` | `passage: ` | `query: ` | — | system |
| `Snowflake/snowflake-arctic-embed-m-v2.0` | `95c2741480856aa9666782eb4afe11959938017f` | empty | `query: ` | `--trust-remote-code --config-kwargs '{"use_memory_efficient_attention": false, "unpad_inputs": false}'` | transformers 4.57.1, sentence-transformers 5.1.2, huggingface-hub 0.36.0, tokenizers 0.22.1 |
| `google/embeddinggemma-300m` | `57c266a740f537b4dc058e1b0cda161fd15afa75` | `title: none \| text: ` | `task: search result \| query: ` | gated model, needs `HF_TOKEN` | system |
| `PORTULAN/serafim-100m-portuguese-pt-sentence-encoder-ir` | `f27c45d197ea6541dd071b1d992ec91776ee76bd` | empty | empty | — | system |

Note: `vectors.py encode` embeds document descriptions only, so pass the **Document prefix** as `--prefix`. The **Query prefix** is applied later when embedding evaluation queries.

## Steps

### 1. Export descriptions on the Mac

Run inside `code/` against the local PostgreSQL database, writing outside the repository:

```bash
uv run --env-file .env python manage.py export_public_descriptions \
  --output ~/.local/share/preparatory-phase-support/battery/descriptions.jsonl.gz
```

This writes `descriptions.jsonl.gz` and `descriptions.jsonl.gz.manifest.json`.

### 2. Create an L4 Colab session

```bash
colab new -s battery --gpu L4
```

The first request can fail with HTTP `503`; retry once if it does. Confirm the runtime with `colab status -s battery`.

### 3. Upload `vectors.py`, the export, and the token file

Create a local file `token-file` containing only the Hugging Face token (needed for gated models such as `google/embeddinggemma-300m`) without printing it to the terminal. Upload the files to `/content/`:

```bash
colab upload -s battery evaluation/battery/vectors.py /content/vectors.py
colab upload -s battery ~/.local/share/preparatory-phase-support/battery/descriptions.jsonl.gz /content/descriptions.jsonl.gz
colab upload -s battery /path/to/token-file /content/token-file
```

Inside remote commands, read the token without echoing it:

```bash
export HF_TOKEN="$(cat /content/token-file)"
```

### 4. Install the pinned stack (Arctic only)

Skip this step for the other three models. For `Snowflake/snowflake-arctic-embed-m-v2.0`, install the pinned versions into `/content/t4lib` and prepend it to `PYTHONPATH`:

```bash
colab ssh -s battery -- pip install --target /content/t4lib --no-deps \
  transformers==4.57.1 \
  sentence-transformers==5.1.2 \
  huggingface-hub==0.36.0 \
  tokenizers==0.22.1
```

When running Arctic on the VM, set `PYTHONPATH=/content/t4lib`.

### 5. Run `encode` detached over `colab ssh`

Always launch `encode` detached with `nohup ... &` over `colab ssh`, because `colab exec` hangs with no streaming output.

Example (`google/embeddinggemma-300m`):

```bash
colab ssh -s battery -- bash -lc '
  set -euo pipefail
  export HF_TOKEN="$(cat /content/token-file)"
  nohup python3 /content/vectors.py encode \
    --input /content/descriptions.jsonl.gz \
    --output-dir /content/out-gemma \
    --model google/embeddinggemma-300m \
    --revision 57c266a740f537b4dc058e1b0cda161fd15afa75 \
    --prefix "title: none | text: " \
    > /content/encode.log 2>&1 < /dev/null &
'
```

For `Snowflake/snowflake-arctic-embed-m-v2.0`, include `PYTHONPATH=/content/t4lib` and the model's extra flags:

```bash
colab ssh -s battery -- bash -lc '
  set -euo pipefail
  export HF_TOKEN="$(cat /content/token-file)"
  PYTHONPATH=/content/t4lib nohup python3 /content/vectors.py encode \
    --input /content/descriptions.jsonl.gz \
    --output-dir /content/out-arctic \
    --model Snowflake/snowflake-arctic-embed-m-v2.0 \
    --revision 95c2741480856aa9666782eb4afe11959938017f \
    --trust-remote-code \
    --config-kwargs '\''{"use_memory_efficient_attention": false, "unpad_inputs": false}'\'' \
    > /content/encode.log 2>&1 < /dev/null &
'
```

If a run is interrupted, re-run the same command targeting the same `--output-dir`; completed `chunk-NNNNN.npy` files are skipped automatically.

### 6. Poll the log

Check progress and confirm completion (`manifest.json` appears only after all chunks succeed):

```bash
colab ssh -s battery -- tail -n 20 /content/encode.log
colab ls -s battery /content/out-gemma
```

### 7. Download the output directory

Each model produces ~30.5 GB across `chunk-*.npy`, `run.json`, and `manifest.json`. At ~5 MB/s, downloading all files takes ~1.7 hours per model. List the directory and download every file into a local directory outside the repository:

```bash
mkdir -p ~/.local/share/preparatory-phase-support/battery/vectors/gemma
for f in $(colab ls -s battery /content/out-gemma); do
  colab download -s battery "/content/out-gemma/$f" \
    "$HOME/.local/share/preparatory-phase-support/battery/vectors/gemma/$f"
done
```

### 8. Run `verify` on the Mac

```bash
uv run python evaluation/battery/vectors.py verify \
  ~/.local/share/preparatory-phase-support/battery/vectors/gemma
```

`verify` checks every chunk's SHA-256, `float32` dtype, shape, and total row count against `manifest.json`, exiting non-zero on any mismatch or missing file.

### 9. Run the Mac counterproof

Encode the first 1,000 rows locally in the matching library stack, then compare against the cloud output:

- For `system`-stack models (`e5`, `gemma`, `serafim`), run from `code/`:

  ```bash
  HF_TOKEN="$(cat /path/to/token-file)" uv run python evaluation/battery/vectors.py encode \
    --input ~/.local/share/preparatory-phase-support/battery/descriptions.jsonl.gz \
    --output-dir ~/.local/share/preparatory-phase-support/battery/counterproof/gemma \
    --model google/embeddinggemma-300m \
    --revision 57c266a740f537b4dc058e1b0cda161fd15afa75 \
    --prefix "title: none | text: " \
    --limit 1000
  ```

- For `Snowflake/snowflake-arctic-embed-m-v2.0`, use a separate isolated environment with the pinned versions (`transformers==4.57.1`, `sentence-transformers==5.1.2`, `huggingface-hub==0.36.0`, `tokenizers==0.22.1`), never the project's system environment:

  ```bash
  /path/to/arctic-venv/bin/python evaluation/battery/vectors.py encode \
    --input ~/.local/share/preparatory-phase-support/battery/descriptions.jsonl.gz \
    --output-dir ~/.local/share/preparatory-phase-support/battery/counterproof/arctic \
    --model Snowflake/snowflake-arctic-embed-m-v2.0 \
    --revision 95c2741480856aa9666782eb4afe11959938017f \
    --trust-remote-code \
    --config-kwargs '{"use_memory_efficient_attention": false, "unpad_inputs": false}' \
    --limit 1000
  ```

Compare the first 1,000 rows of the cloud directory and the Mac counterproof directory:

```bash
uv run python evaluation/battery/vectors.py compare \
  ~/.local/share/preparatory-phase-support/battery/vectors/gemma \
  ~/.local/share/preparatory-phase-support/battery/counterproof/gemma \
  --rows 1000
```

`compare` exits `0` only if `min_cosine >= 0.9999` and `mean_top10_overlap >= 0.99`.

### 10. Stop the session

```bash
colab stop -s battery
```
