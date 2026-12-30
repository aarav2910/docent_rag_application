import { request } from './api'
import { forgetModels } from './models'
import { supabase } from './supabase'

/** Removes the account, documents and chat history for good, then signs out. */
export async function deleteAccount(userId: string): Promise<void> {
  await request('DELETE', '/api/me')
  forgetModels(userId) // the user's own API keys
  await supabase.auth.signOut({ scope: 'local' })
}
