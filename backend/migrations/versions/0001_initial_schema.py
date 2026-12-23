"""initial_schema"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.schema.CreateSequence(sa.Sequence("assignment_seq")))
    op.create_table('inboxes',
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('website_url', sa.String(length=500), nullable=False),
    sa.Column('allowed_origins', postgresql.ARRAY(sa.String(length=300)), nullable=False),
    sa.Column('greeting', sa.String(length=500), nullable=False),
    sa.Column('theme_color', sa.String(length=7), nullable=False),
    sa.Column('auto_assign', sa.Boolean(), nullable=False),
    sa.Column('is_enabled', sa.Boolean(), nullable=False),
    sa.Column('widget_key', sa.String(length=64), nullable=False),
    sa.Column('prechat_enabled', sa.Boolean(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_inboxes')),
    sa.UniqueConstraint('widget_key', name=op.f('uq_inboxes_widget_key'))
    )
    op.create_table('users',
    sa.Column('email', sa.String(length=254), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('password_hash', sa.String(length=255), nullable=False),
    sa.Column('role', sa.String(length=10), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('all_inboxes', sa.Boolean(), nullable=False),
    sa.Column('availability', sa.String(length=10), nullable=False),
    sa.Column('max_open_chats', sa.Integer(), nullable=False),
    sa.Column('token_version', sa.Integer(), nullable=False),
    sa.Column('last_assigned_no', sa.BigInteger(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("availability IN ('online', 'busy', 'offline')", name=op.f('ck_users_availability')),
    sa.CheckConstraint("role IN ('admin', 'agent')", name=op.f('ck_users_role')),
    sa.CheckConstraint('max_open_chats > 0', name=op.f('ck_users_max_open_chats')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_users')),
    sa.UniqueConstraint('email', name=op.f('uq_users_email'))
    )
    op.create_table('inbox_agents',
    sa.Column('inbox_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['inbox_id'], ['inboxes.id'], name=op.f('fk_inbox_agents_inbox_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_inbox_agents_user_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('inbox_id', 'user_id', name=op.f('pk_inbox_agents'))
    )
    op.create_index(op.f('ix_inbox_agents_user_id'), 'inbox_agents', ['user_id'], unique=False)
    op.create_table('prechat_fields',
    sa.Column('inbox_id', sa.Uuid(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('label', sa.String(length=100), nullable=False),
    sa.Column('type', sa.String(length=10), nullable=False),
    sa.Column('required', sa.Boolean(), nullable=False),
    sa.Column('options', postgresql.ARRAY(sa.Text()), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("type IN ('text', 'email', 'phone', 'dropdown', 'textarea')", name=op.f('ck_prechat_fields_type')),
    sa.ForeignKeyConstraint(['inbox_id'], ['inboxes.id'], name=op.f('fk_prechat_fields_inbox_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_prechat_fields'))
    )
    op.create_index(op.f('ix_prechat_fields_inbox_id'), 'prechat_fields', ['inbox_id'], unique=False)
    op.create_table('visitors',
    sa.Column('inbox_id', sa.Uuid(), nullable=False),
    sa.Column('user_agent', sa.String(length=300), nullable=False),
    sa.Column('page_url', sa.String(length=1000), nullable=False),
    sa.Column('ip', sa.String(length=45), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['inbox_id'], ['inboxes.id'], name=op.f('fk_visitors_inbox_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_visitors'))
    )
    op.create_index(op.f('ix_visitors_inbox_id'), 'visitors', ['inbox_id'], unique=False)
    op.create_table('conversations',
    sa.Column('inbox_id', sa.Uuid(), nullable=False),
    sa.Column('visitor_id', sa.Uuid(), nullable=False),
    sa.Column('assignee_id', sa.Uuid(), nullable=True),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('prechat_answers', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('visitor_name', sa.String(length=100), nullable=False),
    sa.Column('visitor_email', sa.String(length=254), nullable=True),
    sa.Column('last_seq', sa.Integer(), nullable=False),
    sa.Column('last_message_preview', sa.String(length=120), nullable=False),
    sa.Column('last_activity_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('unread_staff', sa.Integer(), nullable=False),
    sa.Column('unread_visitor', sa.Integer(), nullable=False),
    sa.Column('last_replier_id', sa.Uuid(), nullable=True),
    sa.Column('resolution_no', sa.Integer(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('open', 'pending', 'resolved')", name=op.f('ck_conversations_status')),
    sa.ForeignKeyConstraint(['assignee_id'], ['users.id'], name=op.f('fk_conversations_assignee_id'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['inbox_id'], ['inboxes.id'], name=op.f('fk_conversations_inbox_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['last_replier_id'], ['users.id'], name=op.f('fk_conversations_last_replier_id'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['visitor_id'], ['visitors.id'], name=op.f('fk_conversations_visitor_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_conversations'))
    )
    op.create_index('ix_conversations_activity', 'conversations', ['last_activity_at'], unique=False)
    op.create_index('ix_conversations_assignee_activity', 'conversations', ['assignee_id', 'last_activity_at'], unique=False)
    op.create_index('ix_conversations_inbox_activity', 'conversations', ['inbox_id', 'last_activity_at'], unique=False)
    op.create_index('ix_conversations_open_by_assignee', 'conversations', ['assignee_id'], unique=False, postgresql_where=sa.text("status = 'open'"))
    op.create_index('ix_conversations_queue', 'conversations', ['created_at'], unique=False, postgresql_where=sa.text("status = 'open' AND assignee_id IS NULL"))
    op.create_index('ix_conversations_visitor_id', 'conversations', ['visitor_id'], unique=False)
    op.create_index('uq_conversations_active_visitor', 'conversations', ['visitor_id'], unique=True, postgresql_where=sa.text("status <> 'resolved'"))
    op.create_table('messages',
    sa.Column('conversation_id', sa.Uuid(), nullable=False),
    sa.Column('seq', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('sender_type', sa.String(length=10), nullable=False),
    sa.Column('sender_id', sa.Uuid(), nullable=True),
    sa.Column('sender_name', sa.String(length=100), nullable=False),
    sa.Column('event_type', sa.String(length=20), nullable=True),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('client_id', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('clock_timestamp()'), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("kind IN ('message', 'note', 'event')", name=op.f('ck_messages_kind')),
    sa.CheckConstraint("sender_type IN ('visitor', 'staff', 'system')", name=op.f('ck_messages_sender_type')),
    sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], name=op.f('fk_messages_conversation_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['sender_id'], ['users.id'], name=op.f('fk_messages_sender_id'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_messages')),
    sa.UniqueConstraint('conversation_id', 'sender_type', 'client_id', name=op.f('uq_messages_conversation_id_sender_type_client_id')),
    sa.UniqueConstraint('conversation_id', 'seq', name=op.f('uq_messages_conversation_id_seq'))
    )
    op.create_table('transcripts',
    sa.Column('conversation_id', sa.Uuid(), nullable=False),
    sa.Column('resolution_no', sa.Integer(), nullable=False),
    sa.Column('up_to_seq', sa.Integer(), nullable=False),
    sa.Column('to_email', sa.String(length=254), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('last_error', sa.String(length=500), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('queued_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("status IN ('pending', 'sent', 'failed')", name=op.f('ck_transcripts_status')),
    sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], name=op.f('fk_transcripts_conversation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_transcripts')),
    sa.UniqueConstraint('conversation_id', 'resolution_no', name=op.f('uq_transcripts_conversation_id_resolution_no'))
    )
    op.create_index('ix_transcripts_pending', 'transcripts', ['queued_at'], unique=False, postgresql_where=sa.text("status = 'pending'"))


def downgrade() -> None:
    op.drop_index('ix_transcripts_pending', table_name='transcripts', postgresql_where=sa.text("status = 'pending'"))
    op.drop_table('transcripts')
    op.drop_table('messages')
    op.drop_index('uq_conversations_active_visitor', table_name='conversations', postgresql_where=sa.text("status <> 'resolved'"))
    op.drop_index('ix_conversations_visitor_id', table_name='conversations')
    op.drop_index('ix_conversations_queue', table_name='conversations', postgresql_where=sa.text("status = 'open' AND assignee_id IS NULL"))
    op.drop_index('ix_conversations_open_by_assignee', table_name='conversations', postgresql_where=sa.text("status = 'open'"))
    op.drop_index('ix_conversations_inbox_activity', table_name='conversations')
    op.drop_index('ix_conversations_assignee_activity', table_name='conversations')
    op.drop_index('ix_conversations_activity', table_name='conversations')
    op.drop_table('conversations')
    op.drop_index(op.f('ix_visitors_inbox_id'), table_name='visitors')
    op.drop_table('visitors')
    op.drop_index(op.f('ix_prechat_fields_inbox_id'), table_name='prechat_fields')
    op.drop_table('prechat_fields')
    op.drop_index(op.f('ix_inbox_agents_user_id'), table_name='inbox_agents')
    op.drop_table('inbox_agents')
    op.drop_table('users')
    op.drop_table('inboxes')
    op.execute(sa.schema.DropSequence(sa.Sequence("assignment_seq")))
