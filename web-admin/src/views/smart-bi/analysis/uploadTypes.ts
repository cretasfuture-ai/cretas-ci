export type SmartBIUploadStatus = 'ready' | 'uploading' | 'success' | 'fail';

export interface SmartBIUploadRawFile extends File {
  uid: number;
}

export interface SmartBIUploadFile {
  name: string;
  size?: number;
  status?: SmartBIUploadStatus;
  uid: number;
  raw?: SmartBIUploadRawFile;
}

export interface SmartBIUploadUserFile {
  name: string;
  size?: number;
  status?: SmartBIUploadStatus;
  uid?: number;
  raw?: SmartBIUploadRawFile;
}
