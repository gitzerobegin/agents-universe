import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import ConversationTreeItem from './ConversationTreeItem.vue'
import type { ConversationItem } from '@/types'

function makeConv(over: Partial<ConversationItem> = {}): ConversationItem {
  return {
    conversation_id: 'c1',
    title: 'Test conversation',
    agent_id: null,
    agent_slug: null,
    token_budget: 128000,
    tokens_used: 0,
    message_count: 5,
    active_task_count: 0,
    total_task_count: 0,
    created_at: '2026-01-01T00:00:00Z',
    ...over,
  }
}

describe('ConversationTreeItem', () => {
  it('shows pulse animation when streaming', () => {
    const wrapper = mount(ConversationTreeItem, {
      props: {
        conversation: makeConv(),
        isActive: false,
        isExpanded: false,
        isStreaming: true,
        tasks: [],
      },
    })
    expect(wrapper.find('.conv-tree-pulse').exists()).toBe(true)
    expect(wrapper.find('.conv-tree-live').text()).toBe('运行中')
    expect(wrapper.find('.conv-tree-item').classes()).toContain('streaming')
  })

  it('hides pulse animation when not streaming', () => {
    const wrapper = mount(ConversationTreeItem, {
      props: {
        conversation: makeConv(),
        isActive: false,
        isExpanded: false,
        isStreaming: false,
        tasks: [],
      },
    })
    expect(wrapper.find('.conv-tree-pulse').exists()).toBe(false)
    expect(wrapper.find('.conv-tree-live').exists()).toBe(false)
    expect(wrapper.find('.conv-tree-item').classes()).not.toContain('streaming')
  })

  it('applies active class when isActive', () => {
    const wrapper = mount(ConversationTreeItem, {
      props: {
        conversation: makeConv(),
        isActive: true,
        isExpanded: false,
        isStreaming: false,
        tasks: [],
      },
    })
    expect(wrapper.find('.conv-tree-item').classes()).toContain('active')
  })

  it('emits select on click', async () => {
    const wrapper = mount(ConversationTreeItem, {
      props: {
        conversation: makeConv(),
        isActive: false,
        isExpanded: false,
        isStreaming: false,
        tasks: [],
      },
    })
    await wrapper.find('.conv-tree-item').trigger('click')
    expect(wrapper.emitted('select')).toHaveLength(1)
  })

  it('emits delete on delete button click', async () => {
    const wrapper = mount(ConversationTreeItem, {
      props: {
        conversation: makeConv(),
        isActive: false,
        isExpanded: false,
        isStreaming: false,
        tasks: [],
      },
    })
    await wrapper.find('.conv-tree-delete-btn').trigger('click')
    expect(wrapper.emitted('delete')).toHaveLength(1)
  })

  it('shows both pulse and active class when streaming and active', () => {
    const wrapper = mount(ConversationTreeItem, {
      props: {
        conversation: makeConv(),
        isActive: true,
        isExpanded: false,
        isStreaming: true,
        tasks: [],
      },
    })
    const item = wrapper.find('.conv-tree-item')
    expect(item.classes()).toContain('active')
    expect(item.classes()).toContain('streaming')
    expect(wrapper.find('.conv-tree-pulse').exists()).toBe(true)
  })
})
