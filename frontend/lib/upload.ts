import { apiErrorMessage, getFiles, getSources, getUploadStatus, uploadPDF } from "./api";
import { useStore } from "./store";

const POLL_MS = 2000;
const MAX_WAIT_MS = 30 * 60_000;

/**
 * Upload PDFs one by one and track each until it is ready or has failed.
 * Works whether the server answers after ingestion or ingests in the background.
 */
export async function uploadDocuments(
  files: File[],
  onResult: (filename: string, error: string | null) => void,
) {
  const { setUploadProgress, clearUploadProgress, setIsUploading, setSources, setFiles, user } = useStore.getState();
  const sameUser = () => useStore.getState().user?.id === user?.id;
  setIsUploading(true);
  try {
    for (const file of files) {
      const name = file.name;
      let error: string | null = null;
      setUploadProgress(name, { filename: name, state: "uploading", progress: 0 });
      try {
        const res = await uploadPDF(file, (p) => {
          if (!sameUser()) return;
          setUploadProgress(name, p < 100
            ? { filename: name, state: "uploading", progress: p }
            : { filename: name, state: "processing", progress: 100 });
        });
        error = await waitUntilReady(res.source || name, res.state);
      } catch (err) {
        error = apiErrorMessage(err, "Upload failed");
      }
      if (!sameUser()) return;
      setUploadProgress(name, error
        ? { filename: name, state: "error", progress: 0, error }
        : { filename: name, state: "ready", progress: 100 });
      setTimeout(() => clearUploadProgress(name), error ? 8000 : 3000);
      onResult(name, error);
    }
    const [sources, docs] = await Promise.all([getSources(), getFiles()]);
    setSources(sources);
    setFiles(docs);
  } catch { /* refreshing the lists is best effort */ }
  finally { if (sameUser()) setIsUploading(false); }
}

/** Resolves to an error message, or null once the document is searchable. */
async function waitUntilReady(source: string, initial: string): Promise<string | null> {
  let state = initial;
  let detail: string | undefined;
  const deadline = Date.now() + MAX_WAIT_MS;
  while (Date.now() < deadline) {
    if (state === "ready" || state === "indexed") return null;
    if (state === "error") return detail || "No text could be extracted from this PDF";
    await new Promise((r) => setTimeout(r, POLL_MS));
    const status = await getUploadStatus(source);
    state = status.state;
    detail = status.error;
  }
  return "Processing is taking too long. Check the document list later.";
}
