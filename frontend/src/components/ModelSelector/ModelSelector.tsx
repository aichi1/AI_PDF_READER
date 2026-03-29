/**
 * ModelSelector — Dropdown for switching between LLM models.
 *
 * Features:
 * - Dropdown: gpt-4o / gpt-4o-mini
 * - Shows cost per 1K tokens next to each option
 * - Persists selection via PUT /api/settings
 * - Fetches current setting on mount via GET /api/settings
 *
 * Tailwind CSS v4
 */

import React, { useState, useEffect, useCallback } from "react";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

interface ModelInfo {
  id: string;
  label: string;
  costPer1k: string;  // Human-readable cost per 1K tokens
}

interface ModelSelectorProps {
  apiBaseUrl?: string;
  onModelChange?: (model: string) => void;
  className?: string;
}

// ---------------------------------------------------------------------------
// Model cost reference (approximate per 1K tokens, input/output blended)
// ---------------------------------------------------------------------------

const MODEL_OPTIONS: ModelInfo[] = [
  { id: "gpt-4o", label: "GPT-4o", costPer1k: "$0.005" },
  { id: "gpt-4o-mini", label: "GPT-4o mini", costPer1k: "$0.00015" },
];

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

const ModelSelector: React.FC<ModelSelectorProps> = ({
  apiBaseUrl = "",
  onModelChange,
  className = "",
}) => {
  const [selectedModel, setSelectedModel] = useState<string>("gpt-4o-mini");
  const [isUpdating, setIsUpdating] = useState(false);

  // Fetch current setting on mount
  useEffect(() => {
    const fetchSettings = async () => {
      try {
        const resp = await fetch(`${apiBaseUrl}/api/settings`);
        if (resp.ok) {
          const data = await resp.json();
          setSelectedModel(data.model);
        }
      } catch {
        // Use default on error
      }
    };
    fetchSettings();
  }, [apiBaseUrl]);

  // Handle model change
  const handleChange = useCallback(
    async (e: React.ChangeEvent<HTMLSelectElement>) => {
      const newModel = e.target.value;
      setSelectedModel(newModel);
      setIsUpdating(true);

      try {
        const resp = await fetch(`${apiBaseUrl}/api/settings`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ model: newModel }),
        });

        if (!resp.ok) {
          // Revert on failure
          const data = await resp.json();
          console.error("Failed to update model:", data);
          // Re-fetch current setting
          const settingsResp = await fetch(`${apiBaseUrl}/api/settings`);
          if (settingsResp.ok) {
            const settings = await settingsResp.json();
            setSelectedModel(settings.model);
          }
          return;
        }

        onModelChange?.(newModel);
      } catch (err) {
        console.error("Model update error:", err);
      } finally {
        setIsUpdating(false);
      }
    },
    [apiBaseUrl, onModelChange]
  );

  return (
    <div className={`flex items-center gap-2 text-xs ${className}`}>
      <label htmlFor="model-selector" className="font-medium text-gray-600">
        モデル:
      </label>
      <select
        id="model-selector"
        value={selectedModel}
        onChange={handleChange}
        disabled={isUpdating}
        className="rounded border border-gray-300 bg-white px-2 py-1 text-xs text-gray-700 focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:opacity-50"
      >
        {MODEL_OPTIONS.map((model) => (
          <option key={model.id} value={model.id}>
            {model.label} ({model.costPer1k}/1K tokens)
          </option>
        ))}
      </select>
      {isUpdating && (
        <span className="inline-block w-3 h-3 border-2 border-blue-500 border-t-transparent rounded-full animate-spin" />
      )}
    </div>
  );
};

export default ModelSelector;
