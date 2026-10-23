import com.arjuna.ats.arjuna.common.arjPropertyManager;

class NarayanaPidProbe {
    public static void main(String[] args) {
        var core = arjPropertyManager.getCoreEnvironmentBean();
        String expected = "com.arjuna.ats.internal.arjuna.utils.MBeanProcessId";
        if (!expected.equals(core.getProcessImplementationClassName())) {
            throw new IllegalStateException("PID_IMPLEMENTATION_NOT_APPLIED");
        }
        if (core.getProcessImplementation().getpid() != ProcessHandle.current().pid()) {
            throw new IllegalStateException("PID_SOURCE_INVALID");
        }
        System.out.println("MBeanProcessId matches actual JVM PID");
    }
}
