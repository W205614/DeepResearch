import { ref, watch, type Ref } from 'vue'
import { api } from './api'

type Role = 'admin' | 'researcher' | 'viewer'
type Member = { subject: string; role: Role; created_at: string; creator: boolean }
type Workspace = { id: string; role: Role }

export function useWorkspaceMembers(
  workspace: Ref<Workspace | null>,
  safely: (operation: () => Promise<void>) => Promise<void>,
) {
  const members = ref<Member[]>([])
  const memberSubject = ref(''), memberRole = ref<Role>('admin'), memberNotice = ref('')
  const savingMember = ref(false), removingMember = ref('')
  let generation = 0

  // A late response must stay stale even after switching back to the original workspace.
  watch([() => workspace.value?.id, () => workspace.value?.role], () => {
    generation++
    members.value = []
    memberSubject.value = memberNotice.value = removingMember.value = ''
    memberRole.value = 'admin'
    savingMember.value = false
  }, { flush: 'sync' })

  async function refreshMembers() {
    const current = workspace.value
    if (current?.role !== 'admin') return
    const version = generation
    const rows = await api<Member[]>(`/api/workspaces/${current.id}/members`, {
      headers: { 'X-Workspace-ID': current.id },
    })
    if (generation === version) members.value = rows
  }

  async function upsertMember() {
    const subject = memberSubject.value.trim(), role = memberRole.value, current = workspace.value
    if (current?.role !== 'admin' || !subject || savingMember.value) return
    const version = generation
    savingMember.value = true
    try {
      await safely(async () => {
        await api(`/api/workspaces/${current.id}/members`, {
          method: 'PUT', headers: { 'X-Workspace-ID': current.id }, body: JSON.stringify({ subject, role }),
        })
        if (generation !== version) return
        await refreshMembers()
        if (generation !== version) return
        if (memberSubject.value.trim() === subject && memberRole.value === role) memberSubject.value = ''
        memberNotice.value = '成员已更新。请让对方刷新工作空间列表并选择此工作空间。'
      })
    } finally {
      if (generation === version) savingMember.value = false
    }
  }

  async function removeMember(subject: string) {
    const current = workspace.value
    if (current?.role !== 'admin' || removingMember.value) return
    if (!window.confirm(`从当前工作空间移除 ${subject}？对方将失去访问权限，已有研究与审核记录会保留。`)) return
    const version = generation
    removingMember.value = subject
    try {
      await safely(async () => {
        await api(`/api/workspaces/${current.id}/members/${encodeURIComponent(subject)}`, {
          method: 'DELETE', headers: { 'X-Workspace-ID': current.id },
        })
        if (generation !== version) return
        await refreshMembers()
        if (generation === version) memberNotice.value = '成员已移除；对方刷新页面后将无法再进入此工作空间。'
      })
    } finally {
      if (generation === version) removingMember.value = ''
    }
  }

  return {
    members, memberSubject, memberRole, memberNotice, savingMember, removingMember,
    refreshMembers, upsertMember, removeMember,
  }
}
