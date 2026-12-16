"use client";
import { useState, useEffect, useCallback } from "react";
import { getPdfImages, type ImageMeta, type Chunk } from "@/lib/api";
import { AuthImage } from "@/components/ui/AuthImage";
import { ImageIcon, X, ChevronLeft, ChevronRight } from "lucide-react";

interface ImageStripProps {
  chunks: Chunk[];
}

/**
 * Horizontal strip of image thumbnails extracted from source PDFs.
 * Appears below "Sources used" in the assistant message bubble.
 * Clicking a thumbnail opens a dialog-based lightbox.
 */
export function ImageStrip({ chunks }: ImageStripProps) {
  const [images, setImages] = useState<ImageMeta[]>([]);
  const [loading, setLoading] = useState(true);
  const [lightboxIdx, setLightboxIdx] = useState<number | null>(null);

  // Deduplicate sources → {source, pages[]}
  const sourcePageMap = useCallback(() => {
    const map = new Map<string, Set<number>>();
    for (const c of chunks) {
      const pages = map.get(c.source) ?? new Set();
      if (c.page) pages.add(typeof c.page === "string" ? parseInt(c.page, 10) : c.page);
      map.set(c.source, pages);
    }
    return map;
  }, [chunks]);

  useEffect(() => {
    let cancelled = false;
    const fetchImages = async () => {
      setLoading(true);
      const map = sourcePageMap();
      const allImages: ImageMeta[] = [];

      const promises = Array.from(map.entries()).map(async ([source, pages]) => {
        try {
          const pageArr = pages.size > 0 ? Array.from(pages) : undefined;
          const imgs = await getPdfImages(source, pageArr);
          return imgs;
        } catch {
          return [];
        }
      });

      const results = await Promise.all(promises);
      for (const imgs of results) allImages.push(...imgs);

      if (!cancelled) {
        setImages(allImages);
        setLoading(false);
      }
    };
    fetchImages();
    return () => { cancelled = true; };
  }, [sourcePageMap]);

  if (loading || images.length === 0) return null;

  const openLightbox = (idx: number) => setLightboxIdx(idx);
  const closeLightbox = () => setLightboxIdx(null);
  const prevImage = () => setLightboxIdx((i) => (i !== null && i > 0 ? i - 1 : i));
  const nextImage = () => setLightboxIdx((i) => (i !== null && i < images.length - 1 ? i + 1 : i));

  const displayImages = images.slice(0, 6);

  return (
    <>
      {/* Badge + thumbnail strip */}
      <div className="mt-3 pt-2 border-t border-surface-border/50">
        <div className="flex items-center gap-1.5 mb-2">
          <ImageIcon size={12} className="text-cegid-blue" />
          <span className="text-[10px] font-semibold text-cegid-blue uppercase tracking-wider">
            {images.length} image{images.length !== 1 ? "s" : ""} found
          </span>
        </div>
        <div className="flex gap-2 overflow-x-auto pb-1 scrollbar-hide">
          {displayImages.map((img, idx) => (
            <button
              key={img.image_id}
              onClick={(e) => { e.stopPropagation(); openLightbox(idx); }}
              className="relative flex-shrink-0 group rounded-lg overflow-hidden border border-surface-border
                         hover:border-cegid-blue hover:shadow-md transition-all duration-200
                         focus:outline-none focus:ring-2 focus:ring-cegid-blue/30"
              title={`Page ${img.page}`}
            >
              <AuthImage
                imageId={img.image_id}
                alt={`PDF image — page ${img.page}`}
                className="w-20 h-[60px] object-cover bg-surface-muted"
              />
              {/* Page label overlay */}
              <span className="absolute bottom-0 left-0 right-0 bg-black/60 text-white text-[9px]
                              text-center py-0.5 font-medium opacity-0 group-hover:opacity-100
                              transition-opacity duration-150">
                p.{img.page}
              </span>
            </button>
          ))}
          {images.length > 6 && (
            <div className="flex items-center justify-center w-16 h-[60px] rounded-lg border border-dashed
                          border-surface-border text-text-muted text-xs font-medium flex-shrink-0">
              +{images.length - 6}
            </div>
          )}
        </div>
      </div>

      {/* Lightbox dialog */}
      {lightboxIdx !== null && (
        <dialog
          open
          onClick={closeLightbox}
          className="fixed inset-0 z-[9999] w-full h-full bg-black/80 backdrop-blur-sm
                     flex items-center justify-center m-0 p-0 border-none max-w-none max-h-none"
          style={{ width: "100vw", height: "100vh" }}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="relative max-w-[90vw] max-h-[85vh] flex flex-col items-center gap-3 animate-fade-in"
          >
            {/* Close button */}
            <button
              onClick={closeLightbox}
              className="absolute -top-3 -right-3 z-10 bg-white/90 hover:bg-white rounded-full p-1.5
                         shadow-lg transition-colors"
            >
              <X size={18} className="text-gray-700" />
            </button>

            {/* Image */}
            <AuthImage
              imageId={images[lightboxIdx].image_id}
              alt={`Full-size image — page ${images[lightboxIdx].page}`}
              className="max-w-full max-h-[75vh] rounded-xl shadow-2xl object-contain bg-white"
            />

            {/* Caption */}
            <div className="flex items-center gap-4 bg-white/90 backdrop-blur rounded-full px-5 py-2 shadow-lg">
              {/* Prev button */}
              <button
                onClick={prevImage}
                disabled={lightboxIdx === 0}
                className="p-1 rounded-full hover:bg-gray-100 disabled:opacity-30 transition-colors"
              >
                <ChevronLeft size={18} />
              </button>

              <span className="text-sm text-gray-700 font-medium">
                Page {images[lightboxIdx].page}
                <span className="text-gray-400 ml-2">
                  {lightboxIdx + 1} / {images.length}
                </span>
              </span>

              {/* Next button */}
              <button
                onClick={nextImage}
                disabled={lightboxIdx === images.length - 1}
                className="p-1 rounded-full hover:bg-gray-100 disabled:opacity-30 transition-colors"
              >
                <ChevronRight size={18} />
              </button>
            </div>
          </div>
        </dialog>
      )}
    </>
  );
}
