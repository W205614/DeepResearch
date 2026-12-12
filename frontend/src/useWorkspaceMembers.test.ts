import { afterEach, expect, it, vi } from 'vitest'
import { ref } from 'vue'
import { api } from './api'
import { useWorkspaceMembers } from './useWorkspaceMembers'

vi.mock('./api', () => ({ api: vi.fn() }))

afterEach(() => {
  vi.resetAllMocks()
  vi.unstubAllGlobals()
})

function setup() {
  const workspace = ref({ id: 'first', role: 'admin' as const })
  const state = useWorkspaceMembers(workspace, operation => operation())
  return { workspace, ...state }
}

it('pins member writes and subsequent list refreshes to the selected workspace', async () => {
  const state = setup()
  state.memberSubject.value = ' alice '
  state.memberRole.value = 'viewer'
  const alice = { subject: 'alice', role: 'viewer' }
  vi.mocked(api).mockResolvedValueOnce({}).mockResolvedValueOnce([alice])
  await state.upsertMember()
  const headers = { 'X-Workspace-ID': 'first' }
  const path = '/api/workspaces/first/members'
  expect(api).toHaveBeenNthCalledWith(1, path, { method: 'PUT', headers, body: JSON.stringify(alice) })
  expect(api).toHaveBeenNthCalledWith(2, path, { headers })
  expect(state.members.value).toEqual([alice])
  expect(state.memberSubject.value).toBe('')
  expect(state.savingMember.value).toBe(false)

  vi.stubGlobal('window', { confirm: () => true })
  vi.mocked(api).mockResolvedValueOnce({}).mockResolvedValueOnce([])
  await state.removeMember('alice')
  expect(api).toHaveBeenNthCalledWith(3, path + '/alice', { method: 'DELETE', headers })
  expect(state.members.value).toEqual([])
  expect(state.memberNotice.value).toContain('成员已移除')
})

it('clears pending membership changes and ignores a delayed removal across workspace switches', async () => {
  const state = setup()
  vi.stubGlobal('window', { confirm: () => true })
  const first = state.workspace.value
  state.memberSubject.value = 'alice'
  state.memberRole.value = 'viewer'
  state.memberNotice.value = 'first workspace'
  vi.mocked(api).mockResolvedValueOnce([{ subject: 'bob' }])
  await state.refreshMembers()
  const pending = state.removeMember('bob')
  state.workspace.value = { id: 'second', role: 'admin' }
  expect(state.members.value).toEqual([])
  expect(state.memberSubject.value).toBe('')
  expect(state.removingMember.value).toBe('')
  state.workspace.value = first
  await pending
  expect(api).toHaveBeenCalledTimes(2)
  expect(state.memberNotice.value).toBe('')
})
