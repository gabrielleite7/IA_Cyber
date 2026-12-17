// VENOM AI — tipos TypeScript gerados a partir do schema de memoria.
// Gerado por `supabase gen types typescript --project-id <ref> --schema public`.
// NAO EDITAR a mao: regere apos cada migration em `supabase/migrations/`.

export type Json =
  | string
  | number
  | boolean
  | null
  | { [key: string]: Json | undefined }
  | Json[]

export type Database = {
  __InternalSupabase: {
    PostgrestVersion: "17.2"
  }
  public: {
    Tables: {
      venom_commands: {
        Row: {
          command: string
          created_at: string
          event: string
          exit_code: number | null
          id: string
          risk: string
          session_id: string | null
        }
        Insert: {
          command?: string
          created_at?: string
          event?: string
          exit_code?: number | null
          id?: string
          risk?: string
          session_id?: string | null
        }
        Update: {
          command?: string
          created_at?: string
          event?: string
          exit_code?: number | null
          id?: string
          risk?: string
          session_id?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "venom_commands_session_id_fkey"
            columns: ["session_id"]
            isOneToOne: false
            referencedRelation: "venom_sessions"
            referencedColumns: ["id"]
          },
        ]
      }
      venom_findings: {
        Row: {
          created_at: string
          description: string
          evidence: string
          id: string
          session_id: string | null
          severity: string
          title: string
          verified: boolean
        }
        Insert: {
          created_at?: string
          description?: string
          evidence?: string
          id?: string
          session_id?: string | null
          severity?: string
          title: string
          verified?: boolean
        }
        Update: {
          created_at?: string
          description?: string
          evidence?: string
          id?: string
          session_id?: string | null
          severity?: string
          title?: string
          verified?: boolean
        }
        Relationships: [
          {
            foreignKeyName: "venom_findings_session_id_fkey"
            columns: ["session_id"]
            isOneToOne: false
            referencedRelation: "venom_sessions"
            referencedColumns: ["id"]
          },
        ]
      }
      venom_messages: {
        Row: {
          agent: string
          content: string
          created_at: string
          id: string
          role: string
          session_id: string | null
        }
        Insert: {
          agent?: string
          content?: string
          created_at?: string
          id?: string
          role: string
          session_id?: string | null
        }
        Update: {
          agent?: string
          content?: string
          created_at?: string
          id?: string
          role?: string
          session_id?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "venom_messages_session_id_fkey"
            columns: ["session_id"]
            isOneToOne: false
            referencedRelation: "venom_sessions"
            referencedColumns: ["id"]
          },
        ]
      }
      venom_sessions: {
        Row: {
          ended_at: string | null
          id: string
          operator: string
          scope: string
          started_at: string
          title: string
        }
        Insert: {
          ended_at?: string | null
          id?: string
          operator?: string
          scope?: string
          started_at?: string
          title?: string
        }
        Update: {
          ended_at?: string | null
          id?: string
          operator?: string
          scope?: string
          started_at?: string
          title?: string
        }
        Relationships: []
      }
    }
    Views: { [_ in never]: never }
    Functions: { [_ in never]: never }
    Enums: { [_ in never]: never }
    CompositeTypes: { [_ in never]: never }
  }
}
