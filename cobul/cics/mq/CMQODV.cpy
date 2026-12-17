      * MQ object descriptor.
      * Not IBM's copybook: a stand-in with the names and values that
      * programs use (version 1), so that they compile where
      * MQ is not installed.  The real CMQODV is used when it is found.
       10  MQOD.
           15  MQOD-STRUCID            PIC X(4) VALUE 'OD  '.
           15  MQOD-VERSION            PIC S9(9) BINARY VALUE 1.
           15  MQOD-OBJECTTYPE         PIC S9(9) BINARY VALUE 1.
           15  MQOD-OBJECTNAME         PIC X(48) VALUE SPACES.
           15  MQOD-OBJECTQMGRNAME     PIC X(48) VALUE SPACES.
           15  MQOD-DYNAMICQNAME       PIC X(48) VALUE 'CSQ.*'.
           15  MQOD-ALTERNATEUSERID    PIC X(12) VALUE SPACES.
