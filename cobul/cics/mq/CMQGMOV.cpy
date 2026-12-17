      * MQ get-message options.
      * Not IBM's copybook: a stand-in with the names and values that
      * programs use (version 1), so that they compile where
      * MQ is not installed.  The real CMQGMOV is used when it is found.
       10  MQGMO.
           15  MQGMO-STRUCID            PIC X(4) VALUE 'GMO '.
           15  MQGMO-VERSION            PIC S9(9) BINARY VALUE 1.
           15  MQGMO-OPTIONS            PIC S9(9) BINARY VALUE 0.
           15  MQGMO-WAITINTERVAL       PIC S9(9) BINARY VALUE 0.
           15  MQGMO-SIGNAL1            PIC S9(9) BINARY VALUE 0.
           15  MQGMO-SIGNAL2            PIC S9(9) BINARY VALUE 0.
           15  MQGMO-RESOLVEDQNAME      PIC X(48) VALUE SPACES.
