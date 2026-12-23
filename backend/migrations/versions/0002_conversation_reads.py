"""Read position per staff member instead of one shared unread counter"""
from alembic import op
import sqlalchemy as sa

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('conversation_reads',
    sa.Column('conversation_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('read_seq', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], name=op.f('fk_conversation_reads_conversation_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_conversation_reads_user_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('conversation_id', 'user_id', name=op.f('pk_conversation_reads'))
    )
    op.create_index(op.f('ix_conversation_reads_user_id'), 'conversation_reads', ['user_id'], unique=False)
    # Everybody starts where the shared counter was: just before the oldest unread visitor message.
    op.execute("""
        INSERT INTO conversation_reads (conversation_id, user_id, read_seq)
        SELECT c.id, u.id, CASE WHEN c.unread_staff = 0 THEN c.last_seq ELSE (
            SELECT coalesce(min(seq) - 1, 0) FROM (
                SELECT seq FROM messages
                WHERE conversation_id = c.id AND sender_type = 'visitor'
                ORDER BY seq DESC LIMIT c.unread_staff
            ) AS unread
        ) END
        FROM conversations c CROSS JOIN users u
        WHERE c.status <> 'resolved' AND c.last_seq > 0
    """)
    op.drop_column('conversations', 'unread_staff')


def downgrade() -> None:
    op.add_column('conversations', sa.Column('unread_staff', sa.Integer(), server_default='0', nullable=False))
    op.alter_column('conversations', 'unread_staff', server_default=None)
    op.drop_index(op.f('ix_conversation_reads_user_id'), table_name='conversation_reads')
    op.drop_table('conversation_reads')
