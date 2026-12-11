/**
 * PPT Export API Service
 * Handles all PPT export-related API calls
 */

import {
  apiGet,
  apiPost,
  apiDelete,
  ApiClientError,
  getAuthHeaders,
} from "./client";
import type {
  PPTExportRequest,
  PPTExportResponse,
  PPTExportJobResponse,
  PPTExportListResponse,
  PPTExportActivityResponse,
} from "@/types/api/ppt-export";

/**
 * Generate a PPT presentation for a property
 * Returns immediately with a job ID; PPT is generated in background
 */
export async function generatePpt(
  propertyId: string
): Promise<PPTExportJobResponse> {
  const request: PPTExportRequest = { property_id: propertyId };
  return apiPost<PPTExportJobResponse>("/ppt-exports", request);
}

/**
 * Get PPT export status and details
 */
export async function getPptExport(exportId: string): Promise<PPTExportResponse> {
  return apiGet<PPTExportResponse>(`/ppt-exports/${exportId}`);
}

export async function downloadPptFile(exportId: string): Promise<void> {
  const baseUrl = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";
  const response = await fetch(`${baseUrl}/ppt-exports/${exportId}/download`, {
    headers: await getAuthHeaders(),
  });

  if (!response.ok) {
    let detail = `HTTP ${response.status}: ${response.statusText}`;
    try {
      const body = await response.json();
      detail = body.detail || detail;
    } catch {
      // response was not JSON
    }
    throw new ApiClientError(response.status, detail);
  }

  const objectUrl = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = `property-presentation-${exportId}.pptx`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
}

/**
 * List PPT exports for a user with pagination
 */
export async function listPptExports(
  page: number = 1,
  pageSize: number = 10
): Promise<PPTExportListResponse> {
  return apiGet<PPTExportListResponse>("/ppt-exports", {
    page,
    page_size: pageSize,
  });
}

/**
 * Get recent PPT export activity for dashboard
 */
export async function getRecentPptActivity(
  limit: number = 5
): Promise<PPTExportActivityResponse[]> {
  return apiGet<PPTExportActivityResponse[]>("/ppt-exports/user/recent-activity", {
    limit,
  });
}

/**
 * Delete a PPT export record
 */
export async function deletePptExport(exportId: string): Promise<void> {
  return apiDelete<void>(`/ppt-exports/${exportId}`);
}

/**
 * Poll PPT export status until completion or failure
 */
export async function pollPptExportStatus(
  exportId: string,
  options: {
    interval?: number;
    maxAttempts?: number;
    onStatusChange?: (status: PPTExportResponse) => void;
  } = {}
): Promise<PPTExportResponse> {
  const { interval = 2000, maxAttempts = 30, onStatusChange } = options;
  
  let attempts = 0;
  
  return new Promise((resolve, reject) => {
    const poll = async () => {
      attempts++;
      
      try {
        const status = await getPptExport(exportId);
        
        if (onStatusChange) {
          onStatusChange(status);
        }
        
        if (status.status === "completed") {
          resolve(status);
          return;
        }
        
        if (status.status === "failed") {
          reject(new Error(status.error_message || "PPT generation failed"));
          return;
        }
        
        if (attempts >= maxAttempts) {
          reject(new Error("PPT generation timed out"));
          return;
        }
        
        // Continue polling
        setTimeout(poll, interval);
      } catch (error) {
        reject(error);
      }
    };
    
    poll();
  });
}







